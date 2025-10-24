"""
Thermos - Multi-Zone HomeKit Thermostat System

This is the main entry point for the Thermos HomeKit thermostat application.
It creates a HomeKit bridge with multiple thermostat zones, configures GPIO
for sensor power control, and exposes Prometheus metrics.

The application:
1. Creates a HomeKit AccessoryDriver and Bridge
2. Adds thermostat accessories for each configured zone
3. Sets up GPIO pin for temperature sensor power cycling
4. Registers signal handlers for graceful shutdown
5. Starts Prometheus metrics HTTP server
6. Begins the HomeKit server loop

Usage:
    python main.py

Environment:
    - Requires Raspberry Pi with GPIO access
    - Requires Redis running on localhost:6379
    - Requires config/config.json with zone configurations
    - HomeKit pairing QR code displayed on first run

Configuration:
    See config/README.md for configuration details
"""

import logging
import signal
import json
import sys
from typing import List

from prometheus_client import start_http_server
from pyhap.accessory import Bridge
from pyhap.accessory_driver import AccessoryDriver
from RPi import GPIO

from devices import Thermostat, VCC_PIN, CONFIG_FILE_PATH

# Configuration Constants
HOMEKIT_PORT = 51826  # Standard HomeKit port
ACCESSORY_STATE_FILE = './config/accessory.state'
PROMETHEUS_PORT = 8080
BRIDGE_NAME = 'ThermostatBridge'

# Configure logging
# Note: Fixed timestamp format - removed extra 's' after %(asctime)s
logging.basicConfig(
    level=logging.INFO,
    format="[%(module)s] %(asctime)s %(message)s",
    datefmt='%Y-%m-%d %H:%M:%S'
)


def load_zone_names() -> List[str]:
    """
    Load zone names from configuration file.

    Returns:
        List of zone names (e.g., ['Zone1', 'Zone2', ...])

    Raises:
        FileNotFoundError: If config file doesn't exist
        json.JSONDecodeError: If config file is invalid JSON
    """
    try:
        with open(CONFIG_FILE_PATH) as f:
            config = json.load(f)
            zones = list(config.keys())
            logging.info(f"Loaded {len(zones)} zones from config: {', '.join(zones)}")
            return zones
    except FileNotFoundError:
        logging.error(f"Configuration file not found: {CONFIG_FILE_PATH}")
        raise
    except json.JSONDecodeError as e:
        logging.error(f"Invalid JSON in configuration file: {e}")
        raise


def get_bridge(driver: AccessoryDriver) -> Bridge:
    """
    Create a HomeKit bridge with thermostat accessories for each configured zone.

    This function:
    1. Loads zone names from config.json
    2. Creates a Thermostat accessory for each zone
    3. Adds all thermostats to a HomeKit bridge

    Args:
        driver: The AccessoryDriver that will manage the bridge

    Returns:
        Bridge object with all thermostat accessories added

    Raises:
        FileNotFoundError: If config file doesn't exist
        KeyError: If a zone in config is missing required fields
    """
    bridge = Bridge(driver, BRIDGE_NAME)

    # Load zones from configuration
    zone_names = load_zone_names()

    # Create thermostat accessory for each zone
    thermostats = []
    for zone_name in zone_names:
        try:
            thermostat = Thermostat(driver, zone_name)
            bridge.add_accessory(thermostat)
            thermostats.append(thermostat)
            logging.info(f"Added thermostat for {zone_name}")
        except Exception as e:
            logging.error(f"Failed to create thermostat for {zone_name}: {e}")
            raise

    logging.info(f"Bridge created with {len(thermostats)} thermostats")
    return bridge


def setup_sensor_power() -> None:
    """
    Configure GPIO pin for temperature sensor power control.

    This sets up the VCC pin that powers all 1-Wire temperature sensors.
    The pin is set HIGH to provide power, and can be toggled LOW to
    power cycle sensors when errors occur.

    Note:
        Uses the VCC_PIN constant from devices module
    """
    try:
        GPIO.setup(VCC_PIN, GPIO.OUT)
        GPIO.output(VCC_PIN, GPIO.HIGH)
        logging.info(f"Sensor VCC pin {VCC_PIN} initialized (HIGH)")
    except Exception as e:
        logging.error(f"Failed to setup sensor VCC pin: {e}")
        raise


def main() -> None:
    """
    Main application entry point.

    This function:
    1. Creates the HomeKit AccessoryDriver
    2. Sets up the thermostat bridge
    3. Configures sensor power GPIO
    4. Registers signal handlers
    5. Starts Prometheus metrics server
    6. Starts the HomeKit server

    The function blocks until the driver is stopped via signal or error.
    """
    logging.info("=" * 60)
    logging.info("Starting Thermos Multi-Zone Thermostat System")
    logging.info("=" * 60)

    try:
        # Create HomeKit AccessoryDriver
        logging.info(f"Creating AccessoryDriver on port {HOMEKIT_PORT}")
        driver = AccessoryDriver(
            port=HOMEKIT_PORT,
            persist_file=ACCESSORY_STATE_FILE
        )

        # Create and add the bridge with all thermostats
        logging.info("Creating thermostat bridge")
        bridge = get_bridge(driver)
        driver.add_accessory(accessory=bridge)

        # Setup GPIO for temperature sensor power control
        logging.info("Setting up sensor power control")
        setup_sensor_power()

        # Register signal handler for graceful shutdown
        signal.signal(signal.SIGTERM, driver.signal_handler)
        logging.info("Registered SIGTERM signal handler")

        # Start Prometheus metrics HTTP server
        logging.info(f"Starting Prometheus metrics server on port {PROMETHEUS_PORT}")
        start_http_server(PROMETHEUS_PORT)

        # Start the HomeKit server (blocks until stopped)
        logging.info("Starting HomeKit server")
        logging.info("=" * 60)
        logging.info("Thermos is running - pair with HomeKit using the QR code above")
        logging.info("Press Ctrl+C to stop")
        logging.info("=" * 60)
        driver.start()

    except KeyboardInterrupt:
        logging.info("Received keyboard interrupt, shutting down")
    except Exception as e:
        logging.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)
    finally:
        # Cleanup GPIO on exit
        try:
            GPIO.cleanup()
            logging.info("GPIO cleanup complete")
        except Exception as e:
            logging.error(f"Error during GPIO cleanup: {e}")

        logging.info("Thermos shutdown complete")


if __name__ == '__main__':
    main()
