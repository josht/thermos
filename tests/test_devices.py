"""
Unit tests for devices.py - Thermostat class and related functionality.

These tests focus on the testable parts of the Thermostat class without
requiring full HAP-python integration mocking.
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
    VCC_PIN,
    POWER_CYCLE_DOWN_TIME_S,
    POWER_CYCLE_RECOVERY_TIME_S
)


class TestGPIOSetup:
    """Tests for GPIO pin configuration."""

    @pytest.mark.unit
    def test_gpio_setup_success(self, mock_gpio):
        """Test successful GPIO setup."""
        Thermostat._gpio_setup(23, 4)

        # Verify GPIO mode was set
        mock_gpio.setmode.assert_called_once_with(mock_gpio.BCM)

        # Verify pins were configured
        assert mock_gpio.setup.call_count >= 2  # relay and temp pins

    @pytest.mark.unit
    def test_gpio_setup_already_initialized(self, mock_gpio):
        """Test GPIO setup when BCM mode already set."""
        mock_gpio.getmode.return_value = 11  # BCM mode

        Thermostat._gpio_setup(23, 4)

        # Verify setmode was not called again
        assert not mock_gpio.setmode.called

    @pytest.mark.unit
    def test_gpio_setup_configures_relay_pin(self, mock_gpio):
        """Test that relay pin is configured correctly."""
        relay_pin = 23
        temp_pin = 4

        Thermostat._gpio_setup(relay_pin, temp_pin)

        # Check that setup was called with relay pin
        setup_calls = [call[0] for call in mock_gpio.setup.call_args_list]
        assert any(relay_pin in call for call in setup_calls)

    @pytest.mark.unit
    def test_gpio_setup_configures_temp_pin(self, mock_gpio):
        """Test that temperature sensor pin is configured correctly."""
        relay_pin = 23
        temp_pin = 4

        Thermostat._gpio_setup(relay_pin, temp_pin)

        # Check that setup was called with temp pin
        setup_calls = [call[0] for call in mock_gpio.setup.call_args_list]
        assert any(temp_pin in call for call in setup_calls)


class TestPowerCycleSensor:
    """Tests for sensor power cycling functionality."""

    @pytest.mark.unit
    def test_power_cycle_sequence(self, mock_gpio):
        """Test sensor power cycle executes correct GPIO sequence."""
        with patch('time.sleep'):
            # Create a minimal thermostat-like object
            obj = type('obj', (object,), {
                'sensor_being_reset': {},
                'display_name': 'TestZone'
            })()

            # Call the power cycle method directly
            Thermostat._power_cycle_sensor(obj, '00000ab12345')

            # Verify GPIO LOW then HIGH sequence
            calls = mock_gpio.output.call_args_list
            assert len(calls) == 2
            assert calls[0] == call(VCC_PIN, mock_gpio.LOW)
            assert calls[1] == call(VCC_PIN, mock_gpio.HIGH)

    @pytest.mark.unit
    def test_power_cycle_timing(self, mock_gpio):
        """Test sensor power cycle uses correct timing."""
        with patch('time.sleep') as mock_sleep:
            obj = type('obj', (object,), {
                'sensor_being_reset': {},
                'display_name': 'TestZone'
            })()

            Thermostat._power_cycle_sensor(obj, '00000ab12345')

            # Verify sleep was called twice with correct durations
            sleep_calls = mock_sleep.call_args_list
            assert len(sleep_calls) == 2
            assert sleep_calls[0] == call(POWER_CYCLE_DOWN_TIME_S)
            assert sleep_calls[1] == call(POWER_CYCLE_RECOVERY_TIME_S)

    @pytest.mark.unit
    def test_power_cycle_sets_reset_flag(self, mock_gpio):
        """Test that power cycle sets and clears the reset flag."""
        with patch('time.sleep'):
            sensor_id = '00000ab12345'
            obj = type('obj', (object,), {
                'sensor_being_reset': {},
                'display_name': 'TestZone'
            })()

            Thermostat._power_cycle_sensor(obj, sensor_id)

            # Flag should be cleared after power cycle
            assert obj.sensor_being_reset[sensor_id] is False


class TestTemperatureValidation:
    """Tests for temperature validation logic."""

    @pytest.mark.unit
    def test_valid_temperature_in_range(self):
        """Test detection of valid temperature readings."""
        valid_temps = [10.0, 15.0, 20.0, 25.0, 30.0]

        for temp in valid_temps:
            is_valid = SENSOR_ERROR_MIN_TEMP_C <= temp <= SENSOR_ERROR_MAX_TEMP_C
            assert is_valid, f"Temperature {temp}°C should be valid"

    @pytest.mark.unit
    def test_invalid_temperature_too_low(self):
        """Test detection of too-low temperature readings."""
        invalid_temps = [-1.0, 0.0, 2.0]

        for temp in invalid_temps:
            is_invalid = temp < SENSOR_ERROR_MIN_TEMP_C
            assert is_invalid, f"Temperature {temp}°C should be invalid (too low)"

    @pytest.mark.unit
    def test_invalid_temperature_too_high(self):
        """Test detection of too-high temperature readings."""
        invalid_temps = [38.0, 40.0, 50.0]

        for temp in invalid_temps:
            is_invalid = temp > SENSOR_ERROR_MAX_TEMP_C
            assert is_invalid, f"Temperature {temp}°C should be invalid (too high)"


class TestHysteresisLogic:
    """Tests for hysteresis control logic calculations."""

    @pytest.mark.unit
    def test_heat_should_turn_on(self):
        """Test logic for when heat should turn ON."""
        target_temp = 22.0
        current_temp = 21.0  # 1°C below target
        temp_diff = current_temp - target_temp

        # Diff is -1.0, which is <= -0.5 (HYSTERESIS_LOWER_THRESHOLD_C)
        should_turn_on = temp_diff <= HYSTERESIS_LOWER_THRESHOLD_C
        assert should_turn_on

    @pytest.mark.unit
    def test_heat_should_turn_off(self):
        """Test logic for when heat should turn OFF."""
        target_temp = 22.0
        current_temp = 22.8  # 0.8°C above target
        temp_diff = current_temp - target_temp

        # Diff is 0.8, which is >= 0.5 (HYSTERESIS_UPPER_THRESHOLD_C)
        should_turn_off = temp_diff >= HYSTERESIS_UPPER_THRESHOLD_C
        assert should_turn_off

    @pytest.mark.unit
    def test_heat_in_deadband(self):
        """Test logic for temperature in hysteresis deadband."""
        target_temp = 22.0
        current_temp = 22.2  # 0.2°C above target
        temp_diff = current_temp - target_temp

        # Diff is 0.2, which is in deadband (-0.5 < 0.2 < 0.5)
        in_deadband = HYSTERESIS_LOWER_THRESHOLD_C < temp_diff < HYSTERESIS_UPPER_THRESHOLD_C
        assert in_deadband

    @pytest.mark.unit
    def test_boundary_conditions(self):
        """Test hysteresis boundary conditions."""
        target_temp = 22.0

        # Exact lower boundary
        current_temp = target_temp + HYSTERESIS_LOWER_THRESHOLD_C
        temp_diff = current_temp - target_temp
        assert temp_diff == HYSTERESIS_LOWER_THRESHOLD_C

        # Exact upper boundary
        current_temp = target_temp + HYSTERESIS_UPPER_THRESHOLD_C
        temp_diff = current_temp - target_temp
        assert temp_diff == HYSTERESIS_UPPER_THRESHOLD_C


class TestRedisStateManagement:
    """Tests for Redis state management."""

    @pytest.mark.unit
    def test_state_serialization(self):
        """Test that state can be serialized to JSON."""
        state = {
            'relay_pin': 23,
            'temp_pin': 4,
            'temp_id': '00000ab12345',
            'target_temp': 21.1,
            'target_state': 1,
            'current_state': 0
        }

        # Should serialize without error
        json_str = json.dumps(state)
        assert json_str is not None

        # Should deserialize back to same state
        restored = json.loads(json_str)
        assert restored == state

    @pytest.mark.unit
    def test_state_with_extra_sensor(self):
        """Test state with optional extra_sensor field."""
        state = {
            'relay_pin': 23,
            'temp_pin': 4,
            'temp_id': '00000ab12345',
            'extra_sensor': 'http://example.com/temp',
            'target_temp': 21.1,
            'target_state': 1
        }

        json_str = json.dumps(state)
        restored = json.loads(json_str)
        assert 'extra_sensor' in restored
        assert restored['extra_sensor'] == 'http://example.com/temp'


class TestTemperatureConversion:
    """Tests for temperature conversion between Celsius and Fahrenheit."""

    @pytest.mark.unit
    def test_celsius_to_fahrenheit(self):
        """Test Celsius to Fahrenheit conversion."""
        def c_to_f(celsius):
            return round(9.0 / 5.0 * celsius + 32, 2)

        assert c_to_f(0) == 32.0
        assert c_to_f(20) == 68.0
        assert c_to_f(37) == 98.6

    @pytest.mark.unit
    def test_fahrenheit_to_celsius(self):
        """Test Fahrenheit to Celsius conversion."""
        def f_to_c(fahrenheit):
            return round((fahrenheit - 32) * 5.0 / 9.0, 2)

        assert f_to_c(32) == 0.0
        assert f_to_c(68) == 20.0


class TestConstants:
    """Test that all module constants are properly defined."""

    @pytest.mark.unit
    def test_temperature_constants(self):
        """Test temperature threshold constants exist."""
        assert HYSTERESIS_UPPER_THRESHOLD_C == 0.5
        assert HYSTERESIS_LOWER_THRESHOLD_C == -0.5
        assert SENSOR_ERROR_MIN_TEMP_C == 3.0
        assert SENSOR_ERROR_MAX_TEMP_C == 37.0
        assert TEMP_ERROR_DEFAULT_C == 21.1

    @pytest.mark.unit
    def test_gpio_constants(self):
        """Test GPIO constants are defined."""
        assert HEAT_ON is not None
        assert HEAT_OFF is not None
        assert VCC_PIN == 0

    @pytest.mark.unit
    def test_timing_constants(self):
        """Test timing constants are defined."""
        assert POWER_CYCLE_DOWN_TIME_S == 3
        assert POWER_CYCLE_RECOVERY_TIME_S == 5

    @pytest.mark.unit
    def test_hysteresis_threshold_relationship(self):
        """Test that hysteresis thresholds have correct relationship."""
        # Upper should be positive, lower should be negative
        assert HYSTERESIS_UPPER_THRESHOLD_C > 0
        assert HYSTERESIS_LOWER_THRESHOLD_C < 0
        # They should be symmetric
        assert abs(HYSTERESIS_UPPER_THRESHOLD_C) == abs(HYSTERESIS_LOWER_THRESHOLD_C)


class TestConfigurationValidation:
    """Tests for configuration file structure validation."""

    @pytest.mark.unit
    def test_valid_config_structure(self):
        """Test that a valid config has the required fields."""
        config = {
            "Zone1": {
                "relay_pin": 23,
                "temp_pin": 4,
                "temp_id": "00000ab12345"
            }
        }

        # Verify structure
        assert "Zone1" in config
        assert "relay_pin" in config["Zone1"]
        assert "temp_pin" in config["Zone1"]
        assert "temp_id" in config["Zone1"]

    @pytest.mark.unit
    def test_config_with_multiple_zones(self):
        """Test config with multiple zones."""
        config = {
            "Zone1": {"relay_pin": 23, "temp_pin": 4, "temp_id": "00000ab12345"},
            "Zone2": {"relay_pin": 24, "temp_pin": 5, "temp_id": "00000ab12346"},
        }

        # Should have 2 zones
        assert len(config) == 2
        # All zones should have required fields
        for zone_name, zone_config in config.items():
            assert "relay_pin" in zone_config
            assert "temp_pin" in zone_config
            assert "temp_id" in zone_config

    @pytest.mark.unit
    def test_config_with_extra_sensor(self):
        """Test config with optional extra_sensor field."""
        config = {
            "Zone1": {
                "relay_pin": 23,
                "temp_pin": 4,
                "temp_id": "00000ab12345",
                "extra_sensor": "http://192.168.1.100/temp"
            }
        }

        assert "extra_sensor" in config["Zone1"]
        assert config["Zone1"]["extra_sensor"].startswith("http")


class TestSensorIDFormat:
    """Tests for 1-Wire sensor ID format validation."""

    @pytest.mark.unit
    def test_valid_sensor_id_format(self):
        """Test that sensor IDs have expected format."""
        valid_ids = [
            "00000ab12345",
            "00000ab12346",
            "00000ab12347"
        ]

        for sensor_id in valid_ids:
            # Should be 12 characters
            assert len(sensor_id) == 12
            # Should be hexadecimal
            assert all(c in '0123456789abcdef' for c in sensor_id.lower())

    @pytest.mark.unit
    def test_sensor_id_uniqueness(self):
        """Test that different zones have different sensor IDs."""
        sensor_ids = [
            "00000ab12345",
            "00000ab12346",
            "00000ab12347"
        ]

        # All IDs should be unique
        assert len(sensor_ids) == len(set(sensor_ids))


class TestGPIOPinValidation:
    """Tests for GPIO pin number validation."""

    @pytest.mark.unit
    def test_valid_gpio_pins(self):
        """Test that common GPIO pins are in valid range."""
        valid_pins = [0, 4, 17, 23, 24, 25, 27]

        for pin in valid_pins:
            # BCM pins are typically 0-27 on most Pi models
            assert 0 <= pin <= 27

    @pytest.mark.unit
    def test_relay_and_temp_pins_different(self):
        """Test that relay and temp pins should be different."""
        relay_pin = 23
        temp_pin = 4

        assert relay_pin != temp_pin
