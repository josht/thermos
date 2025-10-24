"""
Pytest configuration and shared fixtures for Thermos tests.

This module provides common fixtures and mocks for testing the thermostat
system without requiring actual hardware or external services.
"""

import json
import sys
from unittest.mock import Mock, MagicMock, patch
import pytest
import fakeredis

# Mock hardware modules before any other imports
# This allows tests to run on non-Raspberry Pi systems
sys.modules['RPi'] = MagicMock()
sys.modules['RPi.GPIO'] = MagicMock()
sys.modules['w1thermsensor'] = MagicMock()

# Set up GPIO constants on the mock
mock_gpio = sys.modules['RPi.GPIO']
mock_gpio.BCM = 11
mock_gpio.LOW = 0
mock_gpio.HIGH = 1
mock_gpio.IN = 0
mock_gpio.OUT = 1
mock_gpio.PUD_OFF = 20
mock_gpio.PUD_UP = 22


@pytest.fixture
def mock_gpio():
    """
    Mock RPi.GPIO module to allow testing without Raspberry Pi hardware.

    Returns:
        MagicMock object with GPIO constants and methods
    """
    with patch('devices.GPIO') as mock:
        # Set up GPIO constants
        mock.BCM = 11
        mock.LOW = 0
        mock.HIGH = 1
        mock.IN = 0
        mock.OUT = 1
        mock.PUD_OFF = 20
        mock.PUD_UP = 22

        # Mock methods
        mock.getmode = Mock(return_value=None)
        mock.setmode = Mock()
        mock.setup = Mock()
        mock.input = Mock(return_value=1)  # Default to HIGH (heat off)
        mock.output = Mock()
        mock.cleanup = Mock()

        yield mock


@pytest.fixture
def mock_redis():
    """
    Provide a fake Redis instance for testing.

    Returns:
        fakeredis.FakeRedis instance with decode_responses=True
    """
    redis_instance = fakeredis.FakeRedis(decode_responses=True)
    with patch('devices.redis.Redis', return_value=redis_instance):
        yield redis_instance


@pytest.fixture
def mock_w1thermsensor():
    """
    Mock W1ThermSensor for testing without actual temperature sensors.

    Returns:
        Mock sensor with configurable temperature readings
    """
    with patch('devices.W1ThermSensor') as mock_class:
        # Create a mock sensor instance
        mock_sensor = Mock()
        mock_sensor.id = '00000ab12345'
        mock_sensor.get_temperature = Mock(return_value=20.0)  # 20°C default

        # Mock get_available_sensors to return our sensor
        mock_class.return_value.get_available_sensors = Mock(return_value=[mock_sensor])

        yield mock_class, mock_sensor


@pytest.fixture
def mock_accessory_driver():
    """
    Mock HAP-python AccessoryDriver for testing HomeKit integration.

    Returns:
        Mock AccessoryDriver instance
    """
    with patch('main.AccessoryDriver') as mock_driver_class:
        mock_driver = Mock()
        mock_driver.add_accessory = Mock()
        mock_driver.start = Mock()
        mock_driver.signal_handler = Mock()
        mock_driver_class.return_value = mock_driver
        yield mock_driver


@pytest.fixture
def sample_config():
    """
    Provide sample configuration data for testing.

    Returns:
        Dictionary with sample zone configurations
    """
    return {
        "Zone1": {
            "relay_pin": 23,
            "temp_pin": 4,
            "temp_id": "00000ab12345"
        },
        "Zone2": {
            "relay_pin": 24,
            "temp_pin": 5,
            "temp_id": "00000ab12346",
            "extra_sensor": "http://example.com/temp"
        },
        "Zone3": {
            "relay_pin": 25,
            "temp_pin": 6,
            "temp_id": "00000ab12347"
        }
    }


@pytest.fixture
def config_file(tmp_path, sample_config):
    """
    Create a temporary config.json file for testing.

    Args:
        tmp_path: pytest's tmp_path fixture
        sample_config: Sample configuration data

    Returns:
        Path to the temporary config file
    """
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    config_file.write_text(json.dumps(sample_config, indent=2))

    # Patch the config file path in both modules
    with patch('devices.CONFIG_FILE_PATH', str(config_file)):
        with patch('main.CONFIG_FILE_PATH', str(config_file)):
            yield str(config_file)


@pytest.fixture
def mock_prometheus():
    """
    Mock Prometheus metrics to avoid actual metric collection.

    Returns:
        Dictionary of mocked metric objects
    """
    with patch('devices.current_temp_gauge') as temp_gauge, \
         patch('devices.target_temp_gauge') as target_gauge, \
         patch('devices.heat_status_gauge') as heat_gauge, \
         patch('devices.response_time_gauge') as response_gauge, \
         patch('devices.reset_error_counter') as reset_counter:

        # Configure mocks
        for gauge in [temp_gauge, target_gauge, heat_gauge, response_gauge]:
            gauge.labels = Mock(return_value=Mock(set=Mock()))

        reset_counter.labels = Mock(return_value=Mock(inc=Mock()))

        yield {
            'current_temp': temp_gauge,
            'target_temp': target_gauge,
            'heat_status': heat_gauge,
            'response_time': response_gauge,
            'reset_error': reset_counter
        }


@pytest.fixture
def mock_homekit_service():
    """
    Mock HomeKit service and characteristics.

    Returns:
        Mock service with characteristic methods
    """
    service = Mock()

    # Create mock characteristics
    current_temp = Mock()
    current_temp.value = 20.0
    current_temp.set_value = Mock()
    current_temp.setter_callback = None

    target_temp = Mock()
    target_temp.value = 21.0
    target_temp.set_value = Mock()
    target_temp.setter_callback = None

    target_state = Mock()
    target_state.value = 1
    target_state.set_value = Mock()
    target_state.allow_invalid_client_values = True
    target_state.setter_callback = None

    current_state = Mock()
    current_state.value = 0
    current_state.set_value = Mock()
    current_state.setter_callback = None

    # Map characteristic names to mocks
    char_map = {
        'CurrentTemperature': current_temp,
        'TargetTemperature': target_temp,
        'TargetHeatingCoolingState': target_state,
        'CurrentHeatingCoolingState': current_state
    }

    service.get_characteristic = lambda name: char_map[name]
    service.configure_char = Mock()

    return service
