"""
Thermos - HomeKit Thermostat Device Implementation

This module provides the core thermostat functionality for multi-zone hydronic
heating systems. It implements a HomeKit accessory that reads temperature from
1-Wire sensors and controls heating relays using Raspberry Pi GPIO.

Classes:
    Thermostat: HomeKit thermostat accessory with hysteresis-based heating control

Constants:
    Temperature thresholds, GPIO states, and timing parameters for sensor control
"""

import time
import json
import logging

import requests
import redis
from RPi import GPIO
from pyhap.accessory import Accessory
from pyhap.const import CATEGORY_THERMOSTAT
from w1thermsensor import W1ThermSensor, NoSensorFoundError, Unit
from prometheus_client import Gauge, Counter


# Temperature and Heating Constants
HYSTERESIS_UPPER_THRESHOLD_C = 0.5  # Celsius - turn off heat when above target + this
HYSTERESIS_LOWER_THRESHOLD_C = -0.5  # Celsius - turn on heat when below target + this
SENSOR_ERROR_MIN_TEMP_C = 3.0  # Celsius - minimum valid temperature reading
SENSOR_ERROR_MAX_TEMP_C = 37.0  # Celsius - maximum valid temperature reading
TEMP_ERROR_DEFAULT_C = 21.1  # Celsius - default temperature on sensor error (70°F)
DEFAULT_TARGET_TEMP_C = 21.1  # Celsius - default target temperature (70°F)

# GPIO State Constants
HEAT_ON = GPIO.LOW
HEAT_OFF = GPIO.HIGH

# Sensor Reset and Timing Constants
VCC_PIN = 0  # GPIO pin for sensor power cycling
POWER_CYCLE_DOWN_TIME_S = 3  # Seconds to hold sensor power off
POWER_CYCLE_RECOVERY_TIME_S = 5  # Seconds to wait after power cycle
TEMP_SENSOR_TIMEOUT_S = 3  # Timeout for HTTP extra_sensor requests

# HomeKit Constants
DEFAULT_TARGET_STATE = 0  # Off by default
TEMP_DISPLAY_UNITS_FAHRENHEIT = 0  # 0 = Fahrenheit, 1 = Celsius

# Redis Configuration
REDIS_HOST = 'localhost'
REDIS_PORT = 6379
REDIS_PASSWORD = ''

# Config File Path
CONFIG_FILE_PATH = 'config/config.json'


# Initialize Prometheus metrics gauges
current_temp_gauge = Gauge(
    "current_temperature",
    "Current room temperature in Fahrenheit",
    labelnames=["room", "heat_status"]
)
target_temp_gauge = Gauge(
    "target_temperature",
    "Target room temperature in Fahrenheit",
    labelnames=["room", "heat_status"]
)
heat_status_gauge = Gauge(
    "heat_status",
    "Heat relay status (0=off, 1=on)",
    labelnames=["room"]
)
response_time_gauge = Gauge(
    "response_time",
    "Temperature sensor response time in seconds",
    labelnames=["room"]
)
reset_error_counter = Counter(
    "reset_error_count",
    "Count of sensor reset attempts due to errors",
    labelnames=["room"]
)

class Thermostat(Accessory):
    """
    HomeKit thermostat accessory for hydronic heating zone control.

    This class implements a hysteresis-based thermostat that:
    - Reads temperature from 1-Wire DS18B20 sensors (or HTTP endpoints)
    - Controls heating relays via Raspberry Pi GPIO
    - Provides HomeKit integration for iOS/Apple devices
    - Persists state in Redis
    - Exposes metrics to Prometheus

    The thermostat uses hysteresis control to prevent rapid on/off cycling:
    - Turns heat ON when temperature drops 0.5°C below target
    - Turns heat OFF when temperature rises 0.5°C above target

    Attributes:
        category (int): HomeKit accessory category (thermostat icon in iOS)
        relay_pin (int): GPIO pin number for heating relay control
        temp_pin (int): GPIO pin number for temperature sensor power
        current_temp: HomeKit characteristic for current temperature
        target_temp: HomeKit characteristic for target temperature
        target_state: HomeKit characteristic for heat on/off request
        current_state: HomeKit characteristic for actual heating state
        prev_status (str): Previous status message (for change detection)
        sensor_being_reset (dict): Tracks which sensors are being power-cycled
        r (redis.Redis): Redis connection for state persistence
    """

    category = CATEGORY_THERMOSTAT  # This is for the icon in the iOS Home app.

    @classmethod
    def _gpio_setup(cls, relay_pin: int, temp_pin: int) -> None:
        """
        Configure GPIO pins for relay control and temperature sensor.

        This method sets up:
        - Relay pin as both INPUT (to read state) and OUTPUT (to control relay)
        - Temperature sensor pin as INPUT with pull-up disabled

        Args:
            relay_pin: GPIO pin number (BCM mode) for heating relay
            temp_pin: GPIO pin number (BCM mode) for temperature sensor

        Raises:
            RuntimeError: If GPIO initialization fails
            ValueError: If pin numbers are invalid

        Note:
            - Uses BCM pin numbering mode
            - Relay operates on active-low logic (LOW = heat on)
            - Internal pull-up resistor disabled for temp sensor
        """
        try:
            if GPIO.getmode() is None:
                GPIO.setmode(GPIO.BCM)

            # Setup relay pin for both reading current state and controlling relay
            # Input mode allows us to read relay status
            GPIO.setup(relay_pin, GPIO.IN)
            # Output mode allows us to control the relay
            GPIO.setup(relay_pin, GPIO.OUT)

            # Setup temperature sensor pin
            # Internal pull-up disabled (external 4.7kΩ pull-up required for 1-Wire)
            GPIO.setup(temp_pin, GPIO.IN, pull_up_down=GPIO.PUD_OFF)

            logging.info(f"GPIO setup complete: relay_pin={relay_pin}, temp_pin={temp_pin}")
        except Exception as e:
            logging.error(f"Failed to setup GPIO pins: {e}")
            raise

    def __init__(self, *args, **kwargs):
        """
        Initialize the thermostat accessory.

        This method:
        1. Initializes the HomeKit accessory and thermostat service
        2. Connects to Redis for state persistence
        3. Loads configuration from config.json
        4. Sets up GPIO pins for relay and temperature sensor
        5. Restores previous state or sets defaults

        Args:
            *args: Positional arguments passed to parent Accessory class
            **kwargs: Keyword arguments passed to parent Accessory class

        Raises:
            FileNotFoundError: If config/config.json doesn't exist
            KeyError: If this thermostat's zone is not in config
            redis.ConnectionError: If Redis is unavailable
            RuntimeError: If GPIO setup fails

        Note:
            Requires self.display_name to be set by parent class to match
            a zone name in config.json (e.g., "Zone1", "Zone2", etc.)
        """
        # If overriding this method, be sure to call the super's implementation first.
        super().__init__(*args, **kwargs)

        # Add the HomeKit thermostat service and get characteristic references
        temp_service = self.add_preload_service('Thermostat')
        self.current_temp = temp_service.get_characteristic('CurrentTemperature')
        self.target_temp = temp_service.get_characteristic('TargetTemperature')
        self.target_state = temp_service.get_characteristic('TargetHeatingCoolingState')
        self.current_state = temp_service.get_characteristic('CurrentHeatingCoolingState')

        # Configure temperature display units to Fahrenheit
        temp_service.configure_char('TemperatureDisplayUnits', value=TEMP_DISPLAY_UNITS_FAHRENHEIT)

        # Allow invalid client values to prevent HomeKit errors during state transitions
        self.target_state.allow_invalid_client_values = True

        # Register callbacks for HomeKit characteristic changes
        self.target_temp.setter_callback = self.target_temp_changed
        self.current_temp.setter_callback = self.current_temp_changed
        self.target_state.setter_callback = self.target_state_changed
        self.current_state.setter_callback = self.current_state_changed

        # Initialize Redis connection for state persistence
        try:
            self.r = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD,
                decode_responses=True
            )
            # Test connection
            self.r.ping()
        except redis.ConnectionError as e:
            logging.error(f"{self.display_name}: Failed to connect to Redis: {e}")
            raise

        # Initialize state in Redis if it doesn't exist
        if not self.r.exists(self.display_name):
            self.r.set(self.display_name, '{}')

        state = json.loads(self.r.get(self.display_name))

        # Load configuration from config.json
        try:
            with open(CONFIG_FILE_PATH) as f:
                data = json.load(f)

                if self.display_name not in data:
                    raise KeyError(f"Zone '{self.display_name}' not found in {CONFIG_FILE_PATH}")

                zone_config = data[self.display_name]
                state['relay_pin'] = zone_config['relay_pin']
                state['temp_pin'] = zone_config['temp_pin']
                state['temp_id'] = zone_config['temp_id']

                # Load extra_sensor URL if configured (optional remote temperature source)
                if 'extra_sensor' in zone_config:
                    state['extra_sensor'] = zone_config['extra_sensor']
                    logging.info(f"{self.display_name} uses extra sensor {state['extra_sensor']}")
        except FileNotFoundError:
            logging.error(f"Config file not found: {CONFIG_FILE_PATH}")
            raise
        except KeyError as e:
            logging.error(f"Configuration error for {self.display_name}: {e}")
            raise

        # Initialize GPIO pins
        self.relay_pin = state['relay_pin']
        self.temp_pin = state['temp_pin']
        self._gpio_setup(self.relay_pin, self.temp_pin)

        # Set default target temperature if not already persisted
        # Using Celsius internally (70°F ≈ 21.1°C)
        state['target_temp'] = state.get('target_temp', DEFAULT_TARGET_TEMP_C)
        self.target_temp.set_value(state['target_temp'])

        # Set default target state (0 = off, 1 = heat)
        state['target_state'] = state.get('target_state', DEFAULT_TARGET_STATE)
        self.target_state.set_value(state['target_state'])

        # Persist initial state
        self.r.set(self.display_name, json.dumps(state))

        # Initialize status tracking
        self.prev_status = ''

        # CRITICAL FIX: Initialize sensor reset tracking as instance variable
        # (was incorrectly created in run() loop scope, causing it to reset every 6 seconds)
        self.sensor_being_reset = {}

        logging.info(f"{self.display_name} initialized: relay_pin={self.relay_pin}, "
                    f"temp_pin={self.temp_pin}, target_temp={state['target_temp']}°C")

    def current_state_changed(self, value: int) -> None:
        """
        Callback when actual heating state changes.

        This is called when the relay actually changes state (heating on/off).
        Persists the new state to Redis for monitoring and recovery.

        Args:
            value: 0 = off, 1 = heating, 2 = cooling (not used)
        """
        json_state = json.loads(self.r.get(self.display_name))
        json_state['current_state'] = value
        self.r.set(self.display_name, json.dumps(json_state))
        logging.debug(f'{self.display_name}: Current state changed to {value}')

    def target_state_changed(self, value: int) -> None:
        """
        Callback when user changes heating mode (on/off).

        This is called when the user requests heating to be turned on or off
        via HomeKit. Persists the user preference to Redis.

        Args:
            value: 0 = off, 1 = heat, 2 = cool (not supported), 3 = auto (not supported)
        """
        json_state = json.loads(self.r.get(self.display_name))
        json_state['target_state'] = value
        self.r.set(self.display_name, json.dumps(json_state))
        logging.info(f'{self.display_name}: Target state changed to {value}')

    def target_temp_changed(self, value: float) -> None:
        """
        Callback when user changes target temperature.

        This is called when the user adjusts the target temperature via HomeKit.
        Temperature is stored in Celsius internally.

        Args:
            value: Target temperature in Celsius
        """
        json_state = json.loads(self.r.get(self.display_name))
        json_state['target_temp'] = value
        self.r.set(self.display_name, json.dumps(json_state))
        temp_f = round(9.0/5.0 * value + 32, 1)
        logging.info(f'{self.display_name}: Target temperature changed to {value}°C ({temp_f}°F)')

    def current_temp_changed(self, value: float) -> None:
        """
        Callback when current temperature is updated.

        This is called when a new temperature reading is set. Currently just
        logs the change for debugging purposes.

        Args:
            value: Current temperature in Celsius
        """
        logging.debug(f'{self.display_name}: Current temperature changed to {value}°C')

    @Accessory.run_at_interval(6)  # Run this method every 6 seconds
    def run(self) -> None:
        """
        Main control loop for the thermostat.

        This method runs every 6 seconds and performs the following:
        1. Reads temperature from 1-Wire sensor or HTTP extra_sensor
        2. Validates temperature reading is within normal range
        3. Power cycles sensor if reading is invalid
        4. Applies hysteresis logic to control heating relay
        5. Updates Prometheus metrics
        6. Logs status changes

        Hysteresis Logic:
        - Heat turns ON when: temp <= target - 0.5°C (prevent oscillation)
        - Heat turns OFF when: temp >= target + 0.5°C (prevent overshoot)
        - Heat stays in current state when: target - 0.5°C < temp < target + 0.5°C

        Returns:
            None (early return if no sensors found)
        """
        # Get list of available 1-Wire temperature sensors
        try:
            sensors = W1ThermSensor().get_available_sensors()
        except NoSensorFoundError:
            logging.error(f'{self.display_name}: No 1-Wire temperature sensors found')
            return

        # Process each sensor
        for sensor in sensors:
            data = json.loads(self.r.get(self.display_name))
            response_time = None

            logging.debug(f'{self.display_name}: Checking sensor {sensor.id}')

            # Only process the sensor configured for this thermostat
            if sensor.id == data['temp_id']:
                # Initialize reset tracking for this sensor if needed
                if sensor.id not in self.sensor_being_reset:
                    self.sensor_being_reset[sensor.id] = False

                # Read temperature with error recovery
                try:
                    start = time.process_time()

                    # Try extra_sensor (HTTP endpoint) if configured, else use 1-Wire sensor
                    if 'extra_sensor' not in data:
                        temp = sensor.get_temperature(Unit.DEGREES_C)
                    else:
                        try:
                            resp = requests.get(data['extra_sensor'], timeout=TEMP_SENSOR_TIMEOUT_S)
                            resp.raise_for_status()
                            temp = resp.json()['temp_c']
                        except requests.exceptions.RequestException as error:
                            # Fallback to local 1-Wire sensor if HTTP request fails
                            temp = sensor.get_temperature(Unit.DEGREES_C)
                            logging.warning(
                                f'{self.display_name}: extra_sensor unavailable, '
                                f'using local sensor {sensor.id} - {error}'
                            )

                    # Validate temperature is within reasonable range (3-37°C / 37-99°F)
                    # Invalid readings (e.g., -0.085°C) indicate sensor errors
                    if temp > SENSOR_ERROR_MAX_TEMP_C or temp < SENSOR_ERROR_MIN_TEMP_C:
                        if not self.sensor_being_reset.get(sensor.id, False):
                            logging.error(
                                f'{self.display_name}: Temperature {temp}°C out of range '
                                f'[{SENSOR_ERROR_MIN_TEMP_C}, {SENSOR_ERROR_MAX_TEMP_C}], '
                                f'power cycling sensor'
                            )
                            self._power_cycle_sensor(sensor.id)
                        else:
                            logging.warning(
                                f'{self.display_name}: Temperature out of range but '
                                f'power cycle already in progress'
                            )
                            time.sleep(POWER_CYCLE_RECOVERY_TIME_S)

                    # Update current temperature
                    self.current_temp.set_value(temp)
                    response_time = time.process_time() - start

                except IndexError as error:
                    response_time = time.process_time() - start
                    logging.error(f'{self.display_name}: Temperature sensor unavailable - {error}')
                    return

                except Exception as exception:
                    response_time = time.process_time() - start
                    reset_error_counter.labels(room=self.display_name).inc()

                    if not self.sensor_being_reset.get(sensor.id, False):
                        logging.error(
                            f'{self.display_name}: Sensor error ({exception}), '
                            f'power cycling sensor'
                        )
                        self._power_cycle_sensor(sensor.id)
                    else:
                        logging.warning(
                            f'{self.display_name}: Sensor error but power cycle '
                            f'already in progress - {exception}'
                        )
                        time.sleep(POWER_CYCLE_RECOVERY_TIME_S)

                    # Set default temperature if current value is invalid
                    if self.current_temp.value < 1:
                        logging.warning(
                            f'{self.display_name}: Setting default temperature {TEMP_ERROR_DEFAULT_C}°C'
                        )
                        self.current_temp.set_value(TEMP_ERROR_DEFAULT_C)

                # Record sensor response time
                if response_time is not None:
                    response_time_gauge.labels(room=self.display_name).set(response_time)

                # Apply hysteresis control logic
                status = ''
                temp_diff = self.current_temp.value - self.target_temp.value

                logging.debug(f'{self.display_name}: target_state={self.target_state.value}, '
                             f'relay_state={GPIO.input(self.relay_pin)}')

                if self.target_state.value == 1:  # Heat requested
                    # Check current relay state (LOW = heat on, HIGH = heat off)
                    relay_is_on = not GPIO.input(self.relay_pin)

                    if relay_is_on:
                        # Heat is currently ON - check if we should turn it off
                        if temp_diff >= HYSTERESIS_UPPER_THRESHOLD_C:
                            status = 'HEAT ON - TEMP ABOVE UPPER THRESHOLD, TURNING OFF'
                            GPIO.output(self.relay_pin, HEAT_OFF)
                            self.current_state.set_value(0)
                        else:
                            status = 'HEAT ON - TEMP BELOW UPPER THRESHOLD, KEEPING ON'
                            GPIO.output(self.relay_pin, HEAT_ON)
                            self.current_state.set_value(1)
                    else:
                        # Heat is currently OFF - check if we should turn it on
                        if temp_diff <= HYSTERESIS_LOWER_THRESHOLD_C:
                            status = 'HEAT OFF - TEMP BELOW LOWER THRESHOLD, TURNING ON'
                            GPIO.output(self.relay_pin, HEAT_ON)
                            self.current_state.set_value(1)
                        else:
                            status = 'HEAT OFF - TEMP ABOVE LOWER THRESHOLD, KEEPING OFF'
                else:
                    # Heat not requested - ensure relay is off
                    status = 'HEAT OFF - NOT REQUESTED'
                    GPIO.output(self.relay_pin, HEAT_OFF)
                    self.current_state.set_value(0)

                # Log only if status changed (reduce log spam)
                if status != self.prev_status:
                    self.prev_status = status
                    log_status = status
                else:
                    log_status = ''
                    logging.debug(f'{self.display_name}: Status unchanged')

                # Convert temperatures to Fahrenheit for display and metrics
                current_temp_f = round(9.0 / 5.0 * self.current_temp.value + 32, 2)
                target_temp_f = round(9.0 / 5.0 * self.target_temp.value + 32, 2)

                # Update Prometheus metrics
                current_temp_gauge.labels(
                    room=self.display_name,
                    heat_status=self.target_state.value
                ).set(current_temp_f)
                target_temp_gauge.labels(
                    room=self.display_name,
                    heat_status=self.target_state.value
                ).set(target_temp_f)
                heat_status_gauge.labels(room=self.display_name).set(
                    0 if GPIO.input(self.relay_pin) else 1
                )

                # Log current status
                if log_status:
                    logging.info(
                        f'{self.display_name}: Current={current_temp_f}°F, '
                        f'Target={target_temp_f}°F, {log_status}'
                    )

    def _power_cycle_sensor(self, sensor_id: str) -> None:
        """
        Power cycle a temperature sensor by toggling its VCC pin.

        This method is called when a sensor returns invalid readings. It:
        1. Sets the sensor_being_reset flag to prevent concurrent resets
        2. Pulls VCC pin LOW to cut power
        3. Waits for sensor to fully discharge
        4. Pulls VCC pin HIGH to restore power
        5. Waits for sensor to reinitialize
        6. Clears the sensor_being_reset flag

        Args:
            sensor_id: The 1-Wire sensor ID (e.g., "00000ab123")

        Note:
            This blocks the run() loop for POWER_CYCLE_DOWN_TIME_S + POWER_CYCLE_RECOVERY_TIME_S seconds
        """
        self.sensor_being_reset[sensor_id] = True
        try:
            GPIO.output(VCC_PIN, GPIO.LOW)
            time.sleep(POWER_CYCLE_DOWN_TIME_S)
            GPIO.output(VCC_PIN, GPIO.HIGH)
            time.sleep(POWER_CYCLE_RECOVERY_TIME_S)
            logging.info(f'{self.display_name}: Power cycle complete for sensor {sensor_id}')
        finally:
            self.sensor_being_reset[sensor_id] = False

    def stop(self) -> None:
        """
        Clean up resources when the accessory is stopped.

        This method is called by the AccessoryDriver during shutdown. It:
        - Closes the Redis connection
        - Logs the shutdown event

        Note:
            GPIO cleanup is handled by the main application, not per-accessory
        """
        logging.info(f'{self.display_name}: Stopping accessory')
        try:
            if hasattr(self, 'r') and self.r:
                self.r.close()
                logging.info(f'{self.display_name}: Redis connection closed')
        except Exception as e:
            logging.error(f'{self.display_name}: Error during cleanup: {e}')