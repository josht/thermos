import time
import requests
import json
import logging
import redis
from RPi import GPIO
from pyhap.accessory import Accessory
from pyhap.const import CATEGORY_SENSOR, CATEGORY_THERMOSTAT
from w1thermsensor import W1ThermSensor, NoSensorFoundError, Unit
from prometheus_client import Gauge, Counter
from typing import Optional

# initialize prometheus metrics gauges
current_temp_gauge = Gauge(f"current_temperature", "Temperature in F", labelnames=["room", "heat_status"])
target_temp_gauge = Gauge(f"target_temperature", "Temperature in F", labelnames=["room", "heat_status"])
heat_status_gauge = Gauge(f"heat_status", "Heat On/Off Status", labelnames=["room"])
response_time_gauge = Gauge(f"response_time", "Temp Sensor Response Time", labelnames=["room"])
reset_error_counter = Counter(f"reset_error_count", "Sensor Reset Errors", labelnames=["room"])

def load_config(display_name: str, config_path: str = 'config/config.json') -> dict:
    """Load configuration for a given thermostat zone from a JSON file."""
    with open(config_path) as f:
        data = json.load(f)
        if display_name not in data:
            raise KeyError(f"No config found for {display_name}")
        return data[display_name]

class Thermostat(Accessory):
    """HomeKit Thermostat accessory for a single zone."""
    category = CATEGORY_THERMOSTAT  # This is for the icon in the iOS Home app.

    @classmethod
    def _gpio_setup(_cls, relay_pin: int, temp_pin: int) -> None:
        if GPIO.getmode() is None:
            GPIO.setmode(GPIO.BCM)
        GPIO.setup(relay_pin, GPIO.IN)
        GPIO.setup(relay_pin, GPIO.OUT)
        GPIO.setup(temp_pin, GPIO.IN, pull_up_down=GPIO.PUD_OFF)

    def __init__(self, *args, redis_client: Optional[redis.Redis] = None, config_path: str = 'config/config.json', **kwargs):
        """Initialize the Thermostat accessory."""
        super().__init__(*args, **kwargs)
        temp_service = self.add_preload_service('Thermostat')
        self.current_temp = temp_service.get_characteristic('CurrentTemperature')
        self.target_temp = temp_service.get_characteristic('TargetTemperature')
        self.target_state = temp_service.get_characteristic('TargetHeatingCoolingState')
        self.current_state = temp_service.get_characteristic('CurrentHeatingCoolingState')
        temp_service.configure_char('TemperatureDisplayUnits', value=0)
        self.target_state.allow_invalid_client_values = True
        self.target_temp.setter_callback = self.target_temp_changed
        self.current_temp.setter_callback = self.current_temp_changed
        self.target_state.setter_callback = self.target_state_changed
        self.current_state.setter_callback = self.current_state_changed
        self.r = redis_client or redis.Redis(host='localhost', port=6379, password='', decode_responses=True)
        if not self.r.exists(self.display_name):
            self.r.set(self.display_name, '{}')
        state = json.loads(self.r.get(self.display_name))
        try:
            config = load_config(self.display_name, config_path)
        except Exception as e:
            logging.error(f"Failed to load config for {self.display_name}: {e}")
            config = {}
        state['relay_pin'] = config.get('relay_pin', 0)
        state['temp_pin'] = config.get('temp_pin', 0)
        state['temp_id'] = config.get('temp_id', '')
        if 'extra_sensor' in config:
            state['extra_sensor'] = config['extra_sensor']
            logging.info(f"{self.display_name} uses extra sensor {state['extra_sensor']}")
        self.relay_pin = state['relay_pin']
        self.temp_pin = state['temp_pin']
        self._gpio_setup(self.relay_pin, self.temp_pin)
        state['target_temp'] = state.get('target_temp', 70)
        self.target_temp.set_value(state['target_temp'])
        state['target_state'] = state.get('target_state', 0)
        self.target_state.set_value(state['target_state'])
        self.r.set(self.display_name, json.dumps(state))
        self.prev_status = ''

    def current_state_changed(self, value):
        """Callback for when the current state changes."""
        json_state = json.loads(self.r.get(self.display_name))
        json_state['current_state'] = value
        self.r.set(self.display_name, json.dumps(json_state))
        print('Current state [TARGET] changed to: ', value)

    def target_state_changed(self, value):
        """Callback for when the target state changes."""
        json_state = json.loads(self.r.get(self.display_name))
        json_state['target_state'] = value
        self.r.set(self.display_name, json.dumps(json_state))
        print('Target State changed to: ', value)

    def target_temp_changed(self, value):
        """Callback for when the target temperature changes."""
        json_state = json.loads(self.r.get(self.display_name))
        json_state['target_temp'] = value
        self.r.set(self.display_name, json.dumps(json_state))
        print('Temperature [TARGET] changed to: ', value)

    def current_temp_changed(self, value):
        """Callback for when the current temperature changes."""
        print('Temperature [CURRENT] changed to: ', value)

    @Accessory.run_at_interval(6)
    def run(self):
        """Main loop for the thermostat accessory."""
        HEAT_ON = GPIO.LOW
        HEAT_OFF = GPIO.HIGH
        try:
            sensors = W1ThermSensor().get_available_sensors()
        except NoSensorFoundError:
            logging.error('NoSensorFoundError')
            return
        sensorBeingReset = dict()
        for sensor in sensors:
            data = json.loads(self.r.get(self.display_name))
            response_time = None
            logging.debug(f'{self.display_name} checking sensor id {sensor.id}')
            if sensor.id == data['temp_id']:
                if sensorBeingReset.get(sensor.id) is None:
                    sensorBeingReset[sensor.id] = False
                vcc_pin = 0
                try:
                    start = time.process_time()
                    if 'extra_sensor' not in data:
                        temp = sensor.get_temperature(Unit.DEGREES_C)
                    else:
                        try:
                            resp = requests.get(data['extra_sensor'], timeout=3)
                            resp.raise_for_status()
                            temp = resp.json()['temp_c']
                        except requests.exceptions.RequestException as error:
                            temp = sensor.get_temperature(Unit.DEGREES_C)
                            logging.error(f'{self.display_name} extra_sensor is unavailable using {sensor.id} - {error}')
                    if temp > 37 or temp < 3:
                        self._reset_sensor(sensor, sensorBeingReset, vcc_pin)
                    self.current_temp.set_value(temp)
                    response_time = time.process_time() - start
                except IndexError as error:
                    response_time = time.process_time() - start
                    logging.error(f'{self.display_name} temperature sensor is unavailable - {error}')
                    return
                except Exception as exception:
                    response_time = time.process_time() - start
                    reset_error_counter.labels(room=self.display_name).inc()
                    self._reset_sensor(sensor, sensorBeingReset, vcc_pin, exception)
                    if self.current_temp.value < 1:
                        self.current_temp.set_value(21.1)
                response_time_gauge.labels(room=self.display_name).set(response_time)
                status = ''
                logging.debug(f'{self.display_name} target_state.value: {self.target_state.value}')
                if self.target_state.value == 1:
                    if not GPIO.input(self.relay_pin):
                        if self.current_temp.value - self.target_temp.value >= 0.5:
                            status = 'HEAT ON - TEMP IS ABOVE TOP THRESHOLD, TURNING OFF'
                            GPIO.output(self.relay_pin, HEAT_OFF)
                            self.current_state.set_value(0)
                        else:
                            status = 'HEAT ON - TEMP IS BELOW TOP THRESHOLD, KEEPING ON'
                            GPIO.output(self.relay_pin, HEAT_ON)
                            self.current_state.set_value(1)
                    elif GPIO.input(self.relay_pin):
                        if self.current_temp.value - self.target_temp.value <= -0.5:
                            status = 'HEAT OFF - TEMP IS BELOW BOTTOM THRESHOLD, TURNING ON'
                            GPIO.output(self.relay_pin, HEAT_ON)
                            self.current_state.set_value(1)
                        else:
                            status = 'HEAT OFF - KEEPING OFF'
                else:
                    status = 'HEAT OFF - NOT REQUESTED'
                    GPIO.output(self.relay_pin, HEAT_OFF)
                    self.current_state.set_value(0)
                logging.debug(f'{self.display_name} (status: {status} | self.prev_status {self.prev_status})')
                if status != self.prev_status:
                    self.prev_status = status
                d = u"\u00b0"
                cf = round(9.0/5.0 * self.current_temp.value + 32, 2)
                tf = round(9.0/5.0 * self.target_temp.value + 32, 2)
                current_temp_gauge.labels(room=self.display_name, heat_status=self.target_state.value).set(cf)
                target_temp_gauge.labels(room=self.display_name, heat_status=self.target_state.value).set(tf)
                heat_status_gauge.labels(room=self.display_name).set(GPIO.input(self.relay_pin))
                logging.info(f'{self.display_name} (Current:{cf}{d}F Target:{tf}{d}F) {status}')

    def _reset_sensor(self, sensor, sensorBeingReset, vcc_pin, exception=None):
        """Helper to power cycle the sensor if reading is out of range or error occurs."""
        if sensorBeingReset.get(sensor.id) is False:
            logging.error(f'{self.display_name} reading out of range - power cycling')
            sensorBeingReset[sensor.id] = True
            GPIO.output(vcc_pin, GPIO.LOW)
            time.sleep(3)
            GPIO.output(vcc_pin, GPIO.HIGH)
            sensorBeingReset[sensor.id] = False
        else:
            logging.error(f'{self.display_name} reading out of range - power cycling - already in progress')
            time.sleep(5)
        if exception:
            logging.error(f'{self.display_name} - {exception}')

    def stop(self):
        """Clean up any resources or perform final actions."""
        print('Stopping accessory.')