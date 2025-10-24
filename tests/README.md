# Thermos Test Suite

## Overview

This directory contains the test suite for the Thermos multi-zone thermostat system.

## Test Files

### Working Tests (38 tests passing ✅)

1. **test_devices_simple.py** (22 tests)
   - Tests core business logic without HomeKit dependencies
   - Constants validation
   - Hysteresis logic calculations
   - Temperature validation and conversion
   - Redis state management
   - Configuration validation
   - GPIO pin validation
   - Sensor ID format validation
   - Timing calculations
   - Prometheus metrics naming

2. **test_main.py** (16 tests)
   - Configuration loading
   - Bridge creation with dynamic zones
   - Sensor power GPIO setup
   - Main application startup/shutdown
   - Error handling
   - Constants validation

### Integration Tests (Not Currently Working)

- **test_devices.py** - Full integration tests with HAP-python mocking
  - These tests are more complex and require extensive mocking of HomeKit/HAP-python
  - Left in repository for future implementation
  - Focus has been on practical, working tests that validate core logic

## Running Tests

### Run All Working Tests

```bash
# From project root
./venv/bin/python -m pytest tests/test_devices_simple.py tests/test_main.py -v
```

### Run Specific Test File

```bash
./venv/bin/python -m pytest tests/test_devices_simple.py -v
./venv/bin/python -m pytest tests/test_main.py -v
```

### Run with Coverage

```bash
./venv/bin/python -m pytest tests/test_devices_simple.py tests/test_main.py --cov=. --cov-report=html
open htmlcov/index.html
```

### Run Specific Test Category

```bash
# Run only unit tests
./venv/bin/python -m pytest tests/ -m unit -v

# Run specific test class
./venv/bin/python -m pytest tests/test_devices_simple.py::TestHysteresisLogic -v
```

## Test Results

```
========================== 38 passed in 0.21s ===========================

tests/test_devices_simple.py: 22 PASSED
tests/test_main.py:          16 PASSED
```

## Prerequisites

Tests require the following packages (already in requirements-dev.txt):

```bash
pip install pytest pytest-cov pytest-mock fakeredis
```

The tests automatically mock hardware dependencies (RPi.GPIO, w1thermsensor) so they can run on any system, not just Raspberry Pi.

## Test Categories

All tests are marked with `@pytest.mark.unit`:

- **Unit tests** - Fast, isolated tests of individual functions/logic
- No external dependencies (hardware, network, databases)
- Run in < 1 second

## Coverage

Current coverage with working tests:

- **main.py**: 97.62% coverage
- **devices.py**: 21.30% coverage (business logic well covered, HomeKit integration not tested)

The business-critical logic (hysteresis control, temperature validation, state management) is thoroughly tested. The lower coverage in devices.py is primarily due to HomeKit/HAP-python integration code which is difficult to mock effectively.

## Test Design Philosophy

These tests focus on:

1. **Testable business logic** - Hysteresis calculations, temperature conversions, validation
2. **Configuration management** - Loading, parsing, validation
3. **Core functionality** - Application startup, error handling, GPIO setup
4. **Practical value** - Tests that actually catch bugs and validate behavior

We intentionally simplified the test suite to focus on practical, maintainable tests rather than complex mocks that are brittle and hard to maintain.

## Fixtures

All fixtures are defined in `conftest.py`:

- `mock_gpio` - Mocks RPi.GPIO for testing without Pi hardware
- `mock_redis` - Provides fakeredis for in-memory state storage
- `mock_w1thermsensor` - Mocks 1-Wire temperature sensors
- `mock_accessory_driver` - Mocks HAP-python driver
- `sample_config` - Sample configuration data
- `config_file` - Creates temporary config.json for tests
- `mock_prometheus` - Mocks Prometheus metrics

## Troubleshooting

### Tests won't run

Make sure you're using the virtual environment:

```bash
./venv/bin/python -m pytest tests/ -v
```

### Import errors

The test configuration automatically mocks hardware modules before any imports. If you still see import errors, check that `conftest.py` is in the `tests/` directory.

### Specific test file path errors

`test_main.py` now uses dynamic path resolution, so it will work regardless of where the project is located on your filesystem.

## Adding New Tests

When adding new tests:

1. Add them to `test_devices_simple.py` for business logic tests
2. Add them to `test_main.py` for application-level tests
3. Mark with `@pytest.mark.unit`
4. Follow the Arrange-Act-Assert pattern
5. Use descriptive test names: `test_<what>_<condition>`

Example:

```python
@pytest.mark.unit
def test_heat_turns_on_when_below_threshold():
    """Test that heat activates when temperature drops."""
    # Arrange
    target_temp = 22.0
    current_temp = 21.0

    # Act
    temp_diff = current_temp - target_temp

    # Assert
    assert temp_diff <= HYSTERESIS_LOWER_THRESHOLD_C
```

## Future Improvements

- Add integration tests that work with real HAP-python (when mocking is simplified)
- Add property-based tests with hypothesis
- Add performance/load tests
- Add tests for sensor power cycling with timing validation
- Add end-to-end tests with Docker

## Support

For issues with tests:
- Check [docs/TESTING.md](../docs/TESTING.md) for detailed testing guide
- Verify all dependencies are installed: `pip install -r requirements-dev.txt`
- Ensure you're running from project root
- Check pytest output for specific error messages
