"""An example of how to setup and start an Accessory.
This is:
1. Create the Accessory object you want.
2. Add it to an AccessoryDriver, which will advertise it on the local network,
    setup a server to answer client queries, etc.
"""
import logging
import signal

from prometheus_client import Gauge, start_http_server

from pyhap.accessory import Bridge
from pyhap.accessory_driver import AccessoryDriver
from RPi import GPIO

from devices import Thermostat

logging.basicConfig(level=logging.INFO, format="[%(module)s] %(asctime)ss %(message)s", datefmt='%Y-%m-%d %H:%M:%S')

# Constants
GPIO_VCC_PIN = 0  # Pin used to power temp sensors
THERMOSTAT_ZONES = 7  # Number of thermostat zones


def get_bridge(driver):
    """Create a Bridge accessory with multiple Thermostat zones."""
    bridge = Bridge(driver, 'ThermostatBridge')
    # Add thermostats for each zone
    for i in range(1, THERMOSTAT_ZONES + 1):
        tstat = Thermostat(driver, f'Zone{i}')
        bridge.add_accessory(tstat)
    return bridge


def setup_gpio():
    """Setup GPIO pin for powering temp sensors."""
    try:
        GPIO.setup(GPIO_VCC_PIN, GPIO.OUT)
        GPIO.output(GPIO_VCC_PIN, GPIO.HIGH)
    except Exception as e:
        logging.error(f"Failed to setup GPIO: {e}")
        raise


def main():
    """Main entry point to start the accessory server."""
    # Start the accessory on port 51826 & save the accessory.state to our custom path
    driver = AccessoryDriver(port=51826, persist_file='./config/accessory.state')
    driver.add_accessory(accessory=get_bridge(driver))

    setup_gpio()

    # We want SIGTERM (terminate) to be handled by the driver itself,
    # so that it can gracefully stop the accessory, server and advertising.
    signal.signal(signal.SIGTERM, driver.signal_handler)

    # Expose metrics
    start_http_server(8080)

    # Start it!
    driver.start()


if __name__ == "__main__":
    main()
