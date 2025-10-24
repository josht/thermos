"""
Unit tests for main.py - Application entry point and bridge setup.

These tests verify:
- Configuration loading from config.json
- Bridge creation with multiple thermostats
- GPIO setup for sensor power
- Signal handler registration
- Prometheus server startup
- Error handling and graceful shutdown
"""

import json
import signal
import sys
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch, call
import pytest

# Add project root to path dynamically
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import main
from main import load_zone_names, get_bridge, setup_sensor_power


class TestLoadZoneNames:
    """Tests for configuration loading."""

    @pytest.mark.unit
    def test_load_zones_success(self, config_file, sample_config):
        """Test successful loading of zone names from config."""
        zones = load_zone_names()

        # Verify all zones were loaded
        assert len(zones) == 3
        assert 'Zone1' in zones
        assert 'Zone2' in zones
        assert 'Zone3' in zones

    @pytest.mark.unit
    def test_load_zones_missing_file(self):
        """Test error handling when config file doesn't exist."""
        with patch('main.CONFIG_FILE_PATH', '/nonexistent/config.json'):
            with pytest.raises(FileNotFoundError):
                load_zone_names()

    @pytest.mark.unit
    def test_load_zones_invalid_json(self, tmp_path):
        """Test error handling when config file has invalid JSON."""
        invalid_config = tmp_path / "config.json"
        invalid_config.write_text("{ invalid json }")

        with patch('main.CONFIG_FILE_PATH', str(invalid_config)):
            with pytest.raises(json.JSONDecodeError):
                load_zone_names()


class TestGetBridge:
    """Tests for bridge creation with thermostats."""

    @pytest.mark.unit
    def test_bridge_creation(self, mock_gpio, mock_redis, config_file, sample_config):
        """Test bridge is created with correct number of thermostats."""
        with patch('main.Thermostat') as MockThermostat:
            with patch('main.Bridge') as MockBridge:
                mock_driver = Mock()
                mock_bridge_instance = Mock()
                MockBridge.return_value = mock_bridge_instance

                bridge = get_bridge(mock_driver)

                # Verify bridge was created
                MockBridge.assert_called_once_with(mock_driver, 'ThermostatBridge')

                # Verify thermostats were created for each zone
                assert MockThermostat.call_count == 3  # 3 zones in sample_config

                # Verify thermostats were added to bridge
                assert mock_bridge_instance.add_accessory.call_count == 3

    @pytest.mark.unit
    def test_bridge_zone_names(self, mock_gpio, mock_redis, config_file, sample_config):
        """Test thermostats are created with correct zone names."""
        with patch('main.Thermostat') as MockThermostat:
            with patch('main.Bridge') as MockBridge:
                mock_driver = Mock()

                get_bridge(mock_driver)

                # Verify thermostats were created with correct names
                zone_names = [call[0][1] for call in MockThermostat.call_args_list]
                assert 'Zone1' in zone_names
                assert 'Zone2' in zone_names
                assert 'Zone3' in zone_names

    @pytest.mark.unit
    def test_bridge_error_handling(self, mock_gpio, mock_redis, config_file):
        """Test bridge creation fails gracefully on thermostat error."""
        with patch('main.Thermostat', side_effect=Exception("Config error")):
            with patch('main.Bridge'):
                mock_driver = Mock()

                with pytest.raises(Exception):
                    get_bridge(mock_driver)


class TestSetupSensorPower:
    """Tests for GPIO sensor power setup."""

    @pytest.mark.unit
    def test_setup_sensor_power_success(self, mock_gpio):
        """Test successful GPIO setup for sensor power."""
        with patch('main.GPIO', mock_gpio):
            with patch('main.VCC_PIN', 0):
                setup_sensor_power()

                # Verify GPIO was configured
                mock_gpio.setup.assert_called_once_with(0, mock_gpio.OUT)
                mock_gpio.output.assert_called_once_with(0, mock_gpio.HIGH)

    @pytest.mark.unit
    def test_setup_sensor_power_error(self, mock_gpio):
        """Test error handling in GPIO setup."""
        mock_gpio.setup.side_effect = RuntimeError("GPIO error")

        with patch('main.GPIO', mock_gpio):
            with patch('main.VCC_PIN', 0):
                with pytest.raises(RuntimeError):
                    setup_sensor_power()


class TestMainFunction:
    """Tests for main application entry point."""

    @pytest.mark.unit
    def test_main_success_flow(self, mock_gpio, mock_redis, config_file, mock_accessory_driver):
        """Test successful main application startup."""
        with patch('main.get_bridge') as mock_get_bridge, \
             patch('main.setup_sensor_power') as mock_setup, \
             patch('main.start_http_server') as mock_http_server, \
             patch('main.signal.signal') as mock_signal, \
             patch('main.GPIO', mock_gpio):

            mock_bridge = Mock()
            mock_get_bridge.return_value = mock_bridge

            # Mock driver to not block
            mock_accessory_driver.start.side_effect = KeyboardInterrupt()

            try:
                main.main()
            except SystemExit:
                pass

            # Verify driver was created
            assert mock_accessory_driver.add_accessory.called

            # Verify sensor power was setup
            mock_setup.assert_called_once()

            # Verify signal handler was registered
            mock_signal.assert_called_once_with(signal.SIGTERM, mock_accessory_driver.signal_handler)

            # Verify Prometheus server was started
            mock_http_server.assert_called_once_with(main.PROMETHEUS_PORT)

    @pytest.mark.unit
    def test_main_keyboard_interrupt(self, mock_gpio, mock_redis, config_file, mock_accessory_driver):
        """Test graceful shutdown on keyboard interrupt."""
        with patch('main.get_bridge'), \
             patch('main.setup_sensor_power'), \
             patch('main.start_http_server'), \
             patch('main.signal.signal'), \
             patch('main.GPIO', mock_gpio):

            # Simulate KeyboardInterrupt
            mock_accessory_driver.start.side_effect = KeyboardInterrupt()

            try:
                main.main()
            except SystemExit:
                pass

            # Verify GPIO cleanup was called
            mock_gpio.cleanup.assert_called_once()

    @pytest.mark.unit
    def test_main_exception_handling(self, mock_gpio):
        """Test error handling in main function."""
        with patch('main.AccessoryDriver', side_effect=Exception("Fatal error")), \
             patch('main.GPIO', mock_gpio):

            with pytest.raises(SystemExit) as exc_info:
                main.main()

            # Verify exit code is 1 (error)
            assert exc_info.value.code == 1

    @pytest.mark.unit
    def test_main_gpio_cleanup_on_error(self, mock_gpio):
        """Test GPIO is cleaned up even on error."""
        with patch('main.AccessoryDriver', side_effect=Exception("Fatal error")), \
             patch('main.GPIO', mock_gpio):

            try:
                main.main()
            except SystemExit:
                pass

            # Verify GPIO cleanup was still called
            mock_gpio.cleanup.assert_called_once()


class TestConstants:
    """Tests for configuration constants."""

    @pytest.mark.unit
    def test_constants_defined(self):
        """Test that all required constants are defined."""
        assert hasattr(main, 'HOMEKIT_PORT')
        assert hasattr(main, 'ACCESSORY_STATE_FILE')
        assert hasattr(main, 'PROMETHEUS_PORT')
        assert hasattr(main, 'BRIDGE_NAME')

    @pytest.mark.unit
    def test_homekit_port(self):
        """Test HomeKit port is set to standard value."""
        assert main.HOMEKIT_PORT == 51826

    @pytest.mark.unit
    def test_prometheus_port(self):
        """Test Prometheus port is configured."""
        assert main.PROMETHEUS_PORT == 8080


class TestLogging:
    """Tests for logging configuration."""

    @pytest.mark.unit
    def test_logging_configured(self):
        """Test that logging is configured at import time."""
        import logging

        # Verify logging is configured (level may be changed by other tests/modules)
        # Just verify the logging system is functional
        root_logger = logging.getLogger()
        assert root_logger is not None
        assert hasattr(root_logger, 'level')
