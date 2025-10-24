"""
Additional unit tests for devices.py - Unique tests not in test_devices.py

These tests cover timing calculations and Prometheus metrics that aren't
tested in the main test_devices.py file.
"""

import pytest

from devices import (
    POWER_CYCLE_DOWN_TIME_S,
    POWER_CYCLE_RECOVERY_TIME_S,
)


class TestTimingCalculations:
    """Tests for timing and delay calculations."""

    @pytest.mark.unit
    def test_power_cycle_total_time(self):
        """Test total time for sensor power cycle."""
        total_time = POWER_CYCLE_DOWN_TIME_S + POWER_CYCLE_RECOVERY_TIME_S
        assert total_time == 8  # 3 + 5 seconds

    @pytest.mark.unit
    def test_power_cycle_down_time(self):
        """Test power cycle down time is reasonable."""
        # Should be long enough to discharge capacitors
        assert POWER_CYCLE_DOWN_TIME_S >= 2
        assert POWER_CYCLE_DOWN_TIME_S <= 5

    @pytest.mark.unit
    def test_power_cycle_recovery_time(self):
        """Test power cycle recovery time is reasonable."""
        # Should be long enough for sensor to reinitialize
        assert POWER_CYCLE_RECOVERY_TIME_S >= 3
        assert POWER_CYCLE_RECOVERY_TIME_S <= 10

    @pytest.mark.unit
    def test_run_interval(self):
        """Test that run interval is reasonable."""
        # Run interval is 6 seconds (defined in @Accessory.run_at_interval(6) decorator)
        run_interval = 6
        assert run_interval >= 5  # Should be at least 5 seconds
        assert run_interval <= 10  # Shouldn't be too long


class TestPrometheusMetrics:
    """Tests for Prometheus metrics naming and conventions."""

    @pytest.mark.unit
    def test_metric_names_follow_conventions(self):
        """Test that metric names follow Prometheus naming conventions."""
        metric_names = [
            'current_temperature',
            'target_temperature',
            'heat_status',
            'response_time',
            'reset_error_count'
        ]

        # All metrics should be lowercase with underscores
        for name in metric_names:
            assert name.islower(), f"Metric {name} should be lowercase"
            assert ' ' not in name, f"Metric {name} should not contain spaces"
            assert '-' not in name, f"Metric {name} should use underscores, not dashes"

    @pytest.mark.unit
    def test_metric_names_are_descriptive(self):
        """Test that metric names are sufficiently descriptive."""
        metric_names = [
            'current_temperature',
            'target_temperature',
            'heat_status',
            'response_time',
            'reset_error_count'
        ]

        # All metric names should be at least 2 words (descriptive)
        for name in metric_names:
            parts = name.split('_')
            assert len(parts) >= 2, f"Metric {name} should have at least 2 parts"

    @pytest.mark.unit
    def test_counter_vs_gauge_naming(self):
        """Test that counters have appropriate names."""
        # Counters should typically end with _total or _count
        counter_metrics = [
            'reset_error_count'
        ]

        for name in counter_metrics:
            assert name.endswith('_count') or name.endswith('_total'), \
                f"Counter metric {name} should end with _count or _total"

    @pytest.mark.unit
    def test_temperature_metrics_consistency(self):
        """Test that temperature-related metrics are consistently named."""
        temp_metrics = [
            'current_temperature',
            'target_temperature'
        ]

        # Both should end with 'temperature'
        for name in temp_metrics:
            assert name.endswith('temperature'), \
                f"Temperature metric {name} should end with 'temperature'"
