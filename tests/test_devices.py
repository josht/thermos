"""
Unit tests for devices.py - Thermostat class and related functionality.

These tests verify:
- Thermostat initialization and configuration loading
- Temperature reading and validation
- Hysteresis heating control logic
- Sensor error recovery and power cycling
- HomeKit callback handling
- State persistence in Redis
- Prometheus metrics updates
"""

import json
import time
from unittest.mock import Mock, MagicMock, patch, call
import pytest

from devices import (
    Thermostat,
    HYSTERESIS_UPPER_THRESHOLD_C,
    HYSTERESIS_LOWER_THRESHOLD_C,
    SENSOR_ERROR_MIN_TEMP_C,
    SENSOR_ERROR_MAX_TEMP_C,
    TEMP_ERROR_DEFAULT_C,
    HEAT_ON,
    HEAT_OFF,
    VCC_PIN
)


class TestThermostatInit:
    """Tests for Thermostat.__init__() initialization."""

    def test_init_basic(self, mock_gpio, mock_redis, config_file, mock_homekit_service):
        """Test basic thermostat initialization with valid configuration."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch.object(Thermostat, '__init__', lambda x, *args, **kwargs: None):
                thermostat = Thermostat.__new__(Thermostat)
                thermostat.display_name = 'Zone1'

                # Manually call the parts of __init__ we want to test
                Thermostat.__init__(thermostat, Mock(), 'Zone1')

                # Verify GPIO was setup
                assert mock_gpio.setup.called

                # Verify Redis connection was established
                assert mock_redis.ping.called

    def test_init_loads_config(self, mock_gpio, mock_redis, config_file, mock_homekit_service):
        """Test that initialization loads configuration from config.json."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            mock_driver = Mock()
            thermostat = Thermostat(mock_driver, 'Zone1')

            # Verify configuration was loaded
            assert thermostat.relay_pin == 23
            assert thermostat.temp_pin == 4

    def test_init_missing_zone(self, mock_gpio, mock_redis, config_file, mock_homekit_service):
        """Test initialization fails gracefully when zone not in config."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with pytest.raises(KeyError):
                Thermostat(Mock(), 'NonExistentZone')

    def test_init_sensor_reset_tracking(self, mock_gpio, mock_redis, config_file, mock_homekit_service):
        """Test that sensor_being_reset is initialized as instance variable."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            # Verify sensor reset tracking was initialized
            assert hasattr(thermostat, 'sensor_being_reset')
            assert isinstance(thermostat.sensor_being_reset, dict)


class TestGPIOSetup:
    """Tests for GPIO pin configuration."""

    def test_gpio_setup_success(self, mock_gpio):
        """Test successful GPIO setup."""
        Thermostat._gpio_setup(23, 4)

        # Verify GPIO mode was set
        mock_gpio.setmode.assert_called_once_with(mock_gpio.BCM)

        # Verify pins were configured
        assert mock_gpio.setup.call_count == 3  # relay input, relay output, temp input

    def test_gpio_setup_already_initialized(self, mock_gpio):
        """Test GPIO setup when BCM mode already set."""
        mock_gpio.getmode.return_value = 11  # BCM mode

        Thermostat._gpio_setup(23, 4)

        # Verify setmode was not called again
        assert not mock_gpio.setmode.called


class TestTemperatureReading:
    """Tests for temperature sensor reading and validation."""

    @pytest.mark.unit
    def test_read_local_sensor(self, mock_gpio, mock_redis, config_file,
                               mock_homekit_service, mock_w1thermsensor):
        """Test reading temperature from local 1-Wire sensor."""
        mock_class, mock_sensor = mock_w1thermsensor
        mock_sensor.get_temperature.return_value = 22.5

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')
            thermostat.run()

            # Verify temperature was read and set
            mock_homekit_service.get_characteristic('CurrentTemperature').set_value.assert_called()

    @pytest.mark.unit
    def test_temperature_out_of_range_triggers_reset(self, mock_gpio, mock_redis,
                                                     config_file, mock_homekit_service,
                                                     mock_w1thermsensor):
        """Test that out-of-range temperature triggers sensor power cycle."""
        mock_class, mock_sensor = mock_w1thermsensor
        # Return temperature outside valid range
        mock_sensor.get_temperature.return_value = 50.0  # > SENSOR_ERROR_MAX_TEMP_C

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch.object(Thermostat, '_power_cycle_sensor') as mock_power_cycle:
                thermostat = Thermostat(Mock(), 'Zone1')
                thermostat.run()

                # Verify power cycle was triggered
                mock_power_cycle.assert_called_once()

    @pytest.mark.unit
    def test_temperature_in_range_no_reset(self, mock_gpio, mock_redis, config_file,
                                           mock_homekit_service, mock_w1thermsensor):
        """Test that valid temperature doesn't trigger power cycle."""
        mock_class, mock_sensor = mock_w1thermsensor
        mock_sensor.get_temperature.return_value = 20.0  # Valid temperature

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch.object(Thermostat, '_power_cycle_sensor') as mock_power_cycle:
                thermostat = Thermostat(Mock(), 'Zone1')
                thermostat.run()

                # Verify power cycle was NOT triggered
                mock_power_cycle.assert_not_called()


class TestHysteresisControl:
    """Tests for hysteresis-based heating control logic."""

    @pytest.mark.unit
    def test_heat_turns_on_when_cold(self, mock_gpio, mock_redis, config_file,
                                     mock_homekit_service, mock_w1thermsensor):
        """Test heat turns ON when temperature drops below lower threshold."""
        mock_class, mock_sensor = mock_w1thermsensor

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            # Set target temp to 22°C, current temp to 21°C
            thermostat.target_temp.value = 22.0
            mock_sensor.get_temperature.return_value = 21.0  # Below target - 0.5

            # Heat is requested
            thermostat.target_state.value = 1

            # Heat is currently off
            mock_gpio.input.return_value = 1  # HIGH = off

            thermostat.run()

            # Verify heat was turned ON
            mock_gpio.output.assert_called_with(thermostat.relay_pin, HEAT_ON)

    @pytest.mark.unit
    def test_heat_turns_off_when_hot(self, mock_gpio, mock_redis, config_file,
                                      mock_homekit_service, mock_w1thermsensor):
        """Test heat turns OFF when temperature rises above upper threshold."""
        mock_class, mock_sensor = mock_w1thermsensor

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            # Set target temp to 22°C, current temp to 22.8°C
            thermostat.target_temp.value = 22.0
            mock_sensor.get_temperature.return_value = 22.8  # Above target + 0.5

            # Heat is requested
            thermostat.target_state.value = 1

            # Heat is currently on
            mock_gpio.input.return_value = 0  # LOW = on

            thermostat.run()

            # Verify heat was turned OFF
            mock_gpio.output.assert_called_with(thermostat.relay_pin, HEAT_OFF)

    @pytest.mark.unit
    def test_heat_stays_on_in_deadband(self, mock_gpio, mock_redis, config_file,
                                        mock_homekit_service, mock_w1thermsensor):
        """Test heat stays ON when temperature is in hysteresis deadband."""
        mock_class, mock_sensor = mock_w1thermsensor

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            # Set target temp to 22°C, current temp to 22.2°C (in deadband)
            thermostat.target_temp.value = 22.0
            mock_sensor.get_temperature.return_value = 22.2

            # Heat is requested
            thermostat.target_state.value = 1

            # Heat is currently on
            mock_gpio.input.return_value = 0  # LOW = on

            thermostat.run()

            # Verify heat stayed ON
            mock_gpio.output.assert_called_with(thermostat.relay_pin, HEAT_ON)

    @pytest.mark.unit
    def test_heat_off_when_not_requested(self, mock_gpio, mock_redis, config_file,
                                          mock_homekit_service, mock_w1thermsensor):
        """Test heat turns OFF when user disables heating."""
        mock_class, mock_sensor = mock_w1thermsensor

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            # Heat is NOT requested
            thermostat.target_state.value = 0

            thermostat.run()

            # Verify heat was turned OFF regardless of temperature
            mock_gpio.output.assert_called_with(thermostat.relay_pin, HEAT_OFF)


class TestSensorErrorRecovery:
    """Tests for sensor error detection and power cycling."""

    @pytest.mark.unit
    def test_power_cycle_sensor(self, mock_gpio, mock_redis, config_file, mock_homekit_service):
        """Test sensor power cycle sequence."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch('time.sleep') as mock_sleep:
                thermostat = Thermostat(Mock(), 'Zone1')
                sensor_id = '00000ab12345'

                thermostat._power_cycle_sensor(sensor_id)

                # Verify power was toggled LOW then HIGH
                calls = mock_gpio.output.call_args_list
                assert call(VCC_PIN, mock_gpio.LOW) in calls
                assert call(VCC_PIN, mock_gpio.HIGH) in calls

                # Verify sleep was called (for timing)
                assert mock_sleep.called

                # Verify reset flag was cleared
                assert thermostat.sensor_being_reset[sensor_id] is False

    @pytest.mark.unit
    def test_no_concurrent_reset(self, mock_gpio, mock_redis, config_file,
                                 mock_homekit_service, mock_w1thermsensor):
        """Test that concurrent power cycles are prevented."""
        mock_class, mock_sensor = mock_w1thermsensor
        mock_sensor.get_temperature.return_value = 50.0  # Out of range

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch.object(Thermostat, '_power_cycle_sensor') as mock_power_cycle:
                thermostat = Thermostat(Mock(), 'Zone1')

                # Simulate reset already in progress
                thermostat.sensor_being_reset[mock_sensor.id] = True

                thermostat.run()

                # Verify power cycle was NOT called again
                mock_power_cycle.assert_not_called()


class TestHomeKitCallbacks:
    """Tests for HomeKit characteristic change callbacks."""

    @pytest.mark.unit
    def test_target_temp_changed_persists(self, mock_gpio, mock_redis, config_file,
                                          mock_homekit_service):
        """Test target temperature change is persisted to Redis."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            new_temp = 23.5
            thermostat.target_temp_changed(new_temp)

            # Verify state was saved to Redis
            state = json.loads(mock_redis.get('Zone1'))
            assert state['target_temp'] == new_temp

    @pytest.mark.unit
    def test_target_state_changed_persists(self, mock_gpio, mock_redis, config_file,
                                           mock_homekit_service):
        """Test heating mode change is persisted to Redis."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            new_state = 1  # Heat on
            thermostat.target_state_changed(new_state)

            # Verify state was saved to Redis
            state = json.loads(mock_redis.get('Zone1'))
            assert state['target_state'] == new_state


class TestPrometheusMetrics:
    """Tests for Prometheus metrics updates."""

    @pytest.mark.unit
    def test_metrics_updated_on_run(self, mock_gpio, mock_redis, config_file,
                                     mock_homekit_service, mock_w1thermsensor,
                                     mock_prometheus):
        """Test that Prometheus metrics are updated during run loop."""
        mock_class, mock_sensor = mock_w1thermsensor

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')
            thermostat.run()

            # Verify metrics were updated
            assert mock_prometheus['current_temp'].labels.called
            assert mock_prometheus['target_temp'].labels.called
            assert mock_prometheus['heat_status'].labels.called


class TestResourceCleanup:
    """Tests for resource cleanup on shutdown."""

    @pytest.mark.unit
    def test_stop_closes_redis(self, mock_gpio, mock_redis, config_file, mock_homekit_service):
        """Test that stop() closes Redis connection."""
        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            thermostat = Thermostat(Mock(), 'Zone1')

            # Call stop
            thermostat.stop()

            # Verify Redis was closed
            assert mock_redis.close.called


class TestExtraSensor:
    """Tests for HTTP-based extra_sensor functionality."""

    @pytest.mark.unit
    def test_extra_sensor_success(self, mock_gpio, mock_redis, config_file,
                                   mock_homekit_service, mock_w1thermsensor):
        """Test reading temperature from HTTP extra_sensor."""
        mock_class, mock_sensor = mock_w1thermsensor

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch('devices.requests.get') as mock_get:
                # Configure mock response
                mock_response = Mock()
                mock_response.json.return_value = {'temp_c': 25.5}
                mock_response.raise_for_status = Mock()
                mock_get.return_value = mock_response

                thermostat = Thermostat(Mock(), 'Zone2')  # Has extra_sensor
                thermostat.run()

                # Verify HTTP request was made
                mock_get.assert_called_once()

                # Verify temperature was set
                assert mock_homekit_service.get_characteristic('CurrentTemperature').set_value.called

    @pytest.mark.unit
    def test_extra_sensor_fallback(self, mock_gpio, mock_redis, config_file,
                                    mock_homekit_service, mock_w1thermsensor):
        """Test fallback to local sensor when extra_sensor fails."""
        mock_class, mock_sensor = mock_w1thermsensor
        mock_sensor.get_temperature.return_value = 20.0

        with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
            with patch('devices.requests.get', side_effect=Exception("Network error")):
                thermostat = Thermostat(Mock(), 'Zone2')  # Has extra_sensor
                thermostat.run()

                # Verify fallback to local sensor
                mock_sensor.get_temperature.assert_called()
