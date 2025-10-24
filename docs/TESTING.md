# Thermos Testing Guide

## Overview

This guide covers running and writing tests for the Thermos thermostat system.

## Quick Start

```bash
# Install test dependencies
pip install -r requirements-dev.txt

# Run all tests
pytest

# Run with verbose output
pytest -v

# Run with coverage
pytest --cov=. --cov-report=term-missing --cov-report=html
```

## Test Organization

```
tests/
├── __init__.py              # Test package marker
├── conftest.py              # Shared fixtures and mocks
├── test_devices.py          # Tests for devices.py (20+ tests)
└── test_main.py             # Tests for main.py (15+ tests)
```

## Test Categories

Tests are marked with pytest markers:

- `@pytest.mark.unit` - Fast unit tests (no external dependencies)
- `@pytest.mark.integration` - Integration tests (may need Redis, mocks)
- `@pytest.mark.slow` - Long-running tests
- `@pytest.mark.hardware` - Requires actual Raspberry Pi hardware

### Run by Category

```bash
# Run only unit tests (fast)
pytest -m unit

# Run integration tests
pytest -m integration

# Skip slow tests
pytest -m "not slow"

# Run only hardware tests (on Raspberry Pi)
pytest -m hardware
```

## Available Fixtures

All fixtures defined in [tests/conftest.py](../tests/conftest.py):

### Hardware Mocks

#### `mock_gpio`
Mocks `RPi.GPIO` module for testing without Raspberry Pi.

**Usage:**
```python
def test_something(mock_gpio):
    # GPIO is automatically mocked
    # Verify GPIO calls:
    mock_gpio.setup.assert_called_once()
```

**Provides:**
- `GPIO.BCM`, `GPIO.LOW`, `GPIO.HIGH`, etc.
- `GPIO.setmode()`, `GPIO.setup()`, `GPIO.input()`, `GPIO.output()`
- All methods return sensible defaults

#### `mock_w1thermsensor`
Mocks W1ThermSensor (1-Wire temperature sensor).

**Usage:**
```python
def test_temperature(mock_w1thermsensor):
    mock_class, mock_sensor = mock_w1thermsensor
    mock_sensor.get_temperature.return_value = 22.5
    # Test code that reads temperature
```

**Provides:**
- Mock sensor with configurable temperature readings
- Sensor ID: `'00000ab12345'`
- Default temp: 20.0°C

### Service Mocks

#### `mock_redis`
Provides fake Redis instance using fakeredis.

**Usage:**
```python
def test_state(mock_redis):
    # Redis is automatically mocked with fakeredis
    # Acts like real Redis but in-memory
    mock_redis.set('key', 'value')
    assert mock_redis.get('key') == 'value'
```

#### `mock_accessory_driver`
Mocks HAP-python AccessoryDriver.

**Usage:**
```python
def test_driver(mock_accessory_driver):
    # Driver is automatically mocked
    mock_accessory_driver.start.assert_called_once()
```

#### `mock_homekit_service`
Mocks HomeKit thermostat service and characteristics.

**Usage:**
```python
def test_homekit(mock_homekit_service):
    current_temp = mock_homekit_service.get_characteristic('CurrentTemperature')
    current_temp.set_value.assert_called()
```

**Characteristics:**
- `CurrentTemperature`
- `TargetTemperature`
- `CurrentHeatingCoolingState`
- `TargetHeatingCoolingState`

#### `mock_prometheus`
Mocks Prometheus metrics to avoid actual metric collection.

**Usage:**
```python
def test_metrics(mock_prometheus):
    # Metrics are automatically mocked
    assert mock_prometheus['current_temp'].labels.called
```

### Configuration Fixtures

#### `sample_config`
Provides sample configuration dictionary.

**Usage:**
```python
def test_config(sample_config):
    assert 'Zone1' in sample_config
    assert sample_config['Zone1']['relay_pin'] == 23
```

**Contains:**
- Zone1, Zone2, Zone3 configurations
- All required fields
- Optional extra_sensor in Zone2

#### `config_file`
Creates temporary config.json file.

**Usage:**
```python
def test_loading(config_file):
    # config_file is path to temporary config.json
    # Automatically cleaned up after test
    data = json.load(open(config_file))
```

## Writing Tests

### Example: Testing Temperature Reading

```python
@pytest.mark.unit
def test_temperature_reading(mock_gpio, mock_redis, config_file,
                             mock_homekit_service, mock_w1thermsensor):
    """Test that temperature is read from sensor and set correctly."""
    # Arrange
    mock_class, mock_sensor = mock_w1thermsensor
    mock_sensor.get_temperature.return_value = 22.5

    with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
        thermostat = Thermostat(Mock(), 'Zone1')

        # Act
        thermostat.run()

        # Assert
        mock_sensor.get_temperature.assert_called()
        mock_homekit_service.get_characteristic('CurrentTemperature').set_value.assert_called()
```

### Example: Testing Hysteresis Logic

```python
@pytest.mark.unit
def test_heat_turns_on_below_threshold(mock_gpio, mock_redis, config_file,
                                        mock_homekit_service, mock_w1thermsensor):
    """Test heat turns ON when temperature drops below lower threshold."""
    # Arrange
    mock_class, mock_sensor = mock_w1thermsensor
    mock_sensor.get_temperature.return_value = 21.0  # Below target

    with patch.object(Thermostat, 'add_preload_service', return_value=mock_homekit_service):
        thermostat = Thermostat(Mock(), 'Zone1')
        thermostat.target_temp.value = 22.0  # Target is 22°C
        thermostat.target_state.value = 1    # Heat requested
        mock_gpio.input.return_value = 1      # Heat currently OFF

        # Act
        thermostat.run()

        # Assert
        mock_gpio.output.assert_called_with(thermostat.relay_pin, GPIO.LOW)
```

### Best Practices

1. **Use descriptive test names**
   ```python
   def test_heat_turns_on_when_cold():  # Good
   def test_relay():                     # Bad
   ```

2. **Follow Arrange-Act-Assert pattern**
   ```python
   # Arrange - Set up test data
   # Act - Execute the code being tested
   # Assert - Verify the results
   ```

3. **Test one thing per test**
   ```python
   def test_temperature_reading():     # Good - tests one thing
       ...

   def test_everything():              # Bad - tests too much
       ...
   ```

4. **Use fixtures for common setup**
   ```python
   def test_a(mock_gpio):  # Reuse fixture
   def test_b(mock_gpio):  # Reuse fixture
   ```

5. **Mark tests appropriately**
   ```python
   @pytest.mark.unit
   def test_fast():
       ...

   @pytest.mark.integration
   def test_with_redis():
       ...
   ```

## Coverage Reports

### Generate Coverage Report

```bash
pytest --cov=. --cov-report=html
```

### View HTML Report

```bash
open htmlcov/index.html  # macOS
xdg-open htmlcov/index.html  # Linux
```

### Coverage Goals

- **Overall:** >80% coverage
- **Critical paths:** 100% coverage
  - Hysteresis logic
  - Sensor error recovery
  - State persistence

### Check Coverage

```bash
pytest --cov=. --cov-report=term-missing
```

Output:
```
Name          Stmts   Miss  Cover   Missing
-------------------------------------------
devices.py      250     35    86%   45-52, 89
main.py         100     15    85%   123-130
-------------------------------------------
TOTAL           350     50    86%
```

## Continuous Integration

### GitHub Actions Example

```yaml
name: Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest

    steps:
    - uses: actions/checkout@v2

    - name: Set up Python
      uses: actions/setup-python@v2
      with:
        python-version: 3.9

    - name: Install dependencies
      run: |
        pip install -r requirements.txt
        pip install -r requirements-dev.txt

    - name: Run tests
      run: |
        pytest --cov=. --cov-report=xml

    - name: Upload coverage
      uses: codecov/codecov-action@v2
```

## Debugging Tests

### Run Single Test

```bash
pytest tests/test_devices.py::TestHysteresisControl::test_heat_turns_on_when_cold
```

### Show Print Statements

```bash
pytest -s  # or --capture=no
```

### Drop into Debugger on Failure

```bash
pytest --pdb
```

### Show Local Variables

```bash
pytest -l  # or --showlocals
```

### Verbose Output

```bash
pytest -vv
```

## Common Issues

### Issue: Import Errors

**Problem:**
```
ModuleNotFoundError: No module named 'devices'
```

**Solution:**
```bash
# Run pytest from project root
cd /path/to/thermos
pytest
```

### Issue: Fixture Not Found

**Problem:**
```
fixture 'mock_gpio' not found
```

**Solution:**
Ensure `conftest.py` is in `tests/` directory and tests run from project root.

### Issue: Mock Not Working

**Problem:**
Tests still access real GPIO/Redis.

**Solution:**
Verify mock is properly patched:
```python
with patch('devices.GPIO') as mock_gpio:  # Correct module path
    # Test code
```

### Issue: Tests Pass Locally, Fail in CI

**Problem:**
Different environment or dependencies.

**Solution:**
- Pin all dependency versions in `requirements-dev.txt`
- Use same Python version locally and in CI
- Check for file path assumptions

## Performance

### Fast Test Execution

Tips for faster test runs:

1. **Use unit tests** - Mock all external dependencies
2. **Run in parallel** - Use pytest-xdist
   ```bash
   pip install pytest-xdist
   pytest -n auto
   ```
3. **Run changed tests only** - Use pytest-testmon
4. **Skip slow tests** - Mark and skip as needed
   ```bash
   pytest -m "not slow"
   ```

### Benchmark

Current test execution time:

```bash
$ pytest --durations=10

slowest 10 test durations:
0.45s test_temperature_reading
0.32s test_hysteresis_control
0.28s test_sensor_error_recovery
...

========= 35 passed in 2.34s ==========
```

## Resources

- **Pytest Documentation:** https://docs.pytest.org/
- **Pytest Fixtures:** https://docs.pytest.org/en/stable/fixture.html
- **Mocking Guide:** https://docs.python.org/3/library/unittest.mock.html
- **FakeRedis:** https://github.com/cunla/fakeredis-py

## Test Development Workflow

1. **Write failing test** (red)
   ```python
   def test_new_feature():
       assert new_feature() == expected
   ```

2. **Implement feature** (green)
   ```python
   def new_feature():
       return expected
   ```

3. **Refactor** (refactor)
   - Clean up code
   - Ensure tests still pass

4. **Commit**
   ```bash
   git add .
   git commit -m "Add new feature with tests"
   ```

## Maintenance

### Update Test Dependencies

```bash
pip install --upgrade pytest pytest-cov pytest-mock
pip freeze > requirements-dev.txt
```

### Review Coverage

Periodically review coverage reports and add tests for uncovered code:

```bash
pytest --cov=. --cov-report=html
open htmlcov/index.html
# Identify uncovered lines and add tests
```

### Clean Up

```bash
# Remove coverage artifacts
rm -rf .coverage htmlcov/

# Remove pytest cache
rm -rf .pytest_cache/

# Remove Python cache
find . -type d -name __pycache__ -exec rm -rf {} +
```
