# Thermos API Documentation

## Table of Contents

1. [HomeKit Characteristics](#homekit-characteristics)
2. [Prometheus Metrics](#prometheus-metrics)
3. [Redis State Structure](#redis-state-structure)
4. [Configuration File Format](#configuration-file-format)
5. [HTTP Extra Sensor API](#http-extra-sensor-api)

---

## HomeKit Characteristics

Thermos exposes standard HomeKit thermostat characteristics through the HAP-python library.

### Thermostat Service

Each zone presents a `Thermostat` service with the following characteristics:

| Characteristic | Type | Access | Range/Values | Description |
|----------------|------|--------|--------------|-------------|
| `CurrentTemperature` | Float | Read | 0-100°C | Current room temperature |
| `TargetTemperature` | Float | Read/Write | 10-38°C | Desired temperature setpoint |
| `CurrentHeatingCoolingState` | Integer | Read | 0=Off, 1=Heat, 2=Cool | Actual heating status |
| `TargetHeatingCoolingState` | Integer | Read/Write | 0=Off, 1=Heat, 3=Auto | Requested heating mode |
| `TemperatureDisplayUnits` | Integer | Read | 0=°F, 1=°C | Temperature unit (always °F) |

### HomeKit Control Flow

```
User adjusts temperature in Apple Home
          ↓
HomeKit sends TargetTemperature change
          ↓
target_temp_changed() callback fires
          ↓
New target saved to Redis
          ↓
Next run() cycle applies hysteresis logic
          ↓
GPIO relay toggled if needed
          ↓
CurrentHeatingCoolingState updated
          ↓
HomeKit UI reflects new state
```

### Pairing with HomeKit

On first run, the application displays a QR code in the console:

```
Scan this code with your HomeKit app on your iOS device:
[QR CODE]
Setup payload: X-HM://[code]
```

Alternatively, use the setup code displayed in the logs to pair manually.

---

## Prometheus Metrics

Thermos exposes metrics on port **8080** at the `/metrics` endpoint.

### Metrics Endpoint

```
http://localhost:8080/metrics
```

### Available Metrics

#### `current_temperature`

- **Type:** Gauge
- **Description:** Current room temperature in Fahrenheit
- **Labels:**
  - `room` - Zone name (e.g., "Zone1")
  - `heat_status` - Target heating state (0=off, 1=heat)

**Example:**
```prometheus
current_temperature{room="Zone1",heat_status="1"} 68.5
current_temperature{room="Zone2",heat_status="0"} 70.2
```

#### `target_temperature`

- **Type:** Gauge
- **Description:** Target room temperature in Fahrenheit
- **Labels:**
  - `room` - Zone name
  - `heat_status` - Target heating state

**Example:**
```prometheus
target_temperature{room="Zone1",heat_status="1"} 70.0
```

#### `heat_status`

- **Type:** Gauge
- **Description:** Heating relay status
- **Labels:**
  - `room` - Zone name
- **Values:**
  - `0` - Relay off (no heating)
  - `1` - Relay on (heating active)

**Example:**
```prometheus
heat_status{room="Zone1"} 1
heat_status{room="Zone2"} 0
```

#### `response_time`

- **Type:** Gauge
- **Description:** Temperature sensor response time in seconds
- **Labels:**
  - `room` - Zone name

**Example:**
```prometheus
response_time{room="Zone1"} 0.023
```

#### `reset_error_count`

- **Type:** Counter
- **Description:** Cumulative count of sensor reset attempts
- **Labels:**
  - `room` - Zone name

**Example:**
```prometheus
reset_error_count{room="Zone1"} 3
```

### Prometheus Query Examples

**Current temperature across all zones:**
```promql
current_temperature
```

**Zones currently heating:**
```promql
heat_status == 1
```

**Average temperature by zone (1 hour):**
```promql
avg_over_time(current_temperature[1h])
```

**Sensor errors in last 24 hours:**
```promql
increase(reset_error_count[24h])
```

**Temperature delta from target:**
```promql
current_temperature - target_temperature
```

---

## Redis State Structure

Each thermostat zone maintains state in Redis as a JSON string.

### Redis Keys

- **Key format:** Zone name (e.g., `"Zone1"`, `"Zone2"`)
- **Value format:** JSON string

### State Schema

```json
{
  "relay_pin": 23,
  "temp_pin": 4,
  "temp_id": "00000ab12345",
  "extra_sensor": "http://192.168.1.100/temp",
  "target_temp": 21.1,
  "target_state": 1,
  "current_state": 1
}
```

### State Fields

| Field | Type | Source | Description |
|-------|------|--------|-------------|
| `relay_pin` | Integer | config.json | GPIO pin for heating relay |
| `temp_pin` | Integer | config.json | GPIO pin for sensor power |
| `temp_id` | String | config.json | 1-Wire sensor ID |
| `extra_sensor` | String | config.json (optional) | HTTP endpoint for remote temp |
| `target_temp` | Float | HomeKit/User | Target temperature (°C) |
| `target_state` | Integer | HomeKit/User | 0=off, 1=heat |
| `current_state` | Integer | System | Actual relay state |

### Redis Operations

**Read state:**
```python
import redis
import json

r = redis.Redis(decode_responses=True)
state = json.loads(r.get('Zone1'))
print(state['target_temp'])
```

**Modify state:**
```python
state['target_temp'] = 22.0
r.set('Zone1', json.dumps(state))
```

**WARNING:** Manually modifying Redis state while the application is running can cause inconsistencies. Use HomeKit to change settings when possible.

---

## Configuration File Format

The system is configured via `config/config.json`.

### File Location

```
/thermos/config/config.json
```

### Schema

```json
{
  "ZoneName": {
    "relay_pin": <GPIO_PIN_NUMBER>,
    "temp_pin": <GPIO_PIN_NUMBER>,
    "temp_id": "<1-WIRE_SENSOR_ID>",
    "extra_sensor": "<HTTP_URL>"  // Optional
  }
}
```

### Example Configuration

```json
{
  "Zone1": {
    "relay_pin": 23,
    "temp_pin": 4,
    "temp_id": "00000ab12345"
  },
  "Zone2": {
    "relay_pin": 24,
    "temp_pin": 5,
    "temp_id": "00000ab12346",
    "extra_sensor": "http://192.168.1.100/api/temperature"
  },
  "Bedroom": {
    "relay_pin": 25,
    "temp_pin": 6,
    "temp_id": "00000ab12347"
  }
}
```

### Field Descriptions

#### `ZoneName` (Key)

- **Type:** String
- **Description:** Unique identifier for the zone
- **Constraints:** Must match HomeKit accessory name
- **Example:** `"Zone1"`, `"Bedroom"`, `"LivingRoom"`

#### `relay_pin`

- **Type:** Integer
- **Description:** BCM GPIO pin number for heating relay control
- **Constraints:** Valid BCM pin (0-27 on most Pi models)
- **Logic:** LOW = heat on, HIGH = heat off

#### `temp_pin`

- **Type:** Integer
- **Description:** BCM GPIO pin number for temperature sensor
- **Constraints:** Valid BCM pin
- **Note:** Used for 1-Wire data line

#### `temp_id`

- **Type:** String
- **Description:** 1-Wire sensor unique ID
- **Format:** 12-digit hexadecimal (without `28-` prefix)
- **Example:** `"00000ab12345"`

**How to find sensor ID:**
```bash
ls /sys/bus/w1/devices/
# Output: 28-00000ab12345
# Use: 00000ab12345 (without 28- prefix)
```

#### `extra_sensor` (Optional)

- **Type:** String (URL)
- **Description:** HTTP endpoint that returns temperature data
- **Format:** Must return JSON: `{"temp_c": <float>}`
- **Fallback:** If request fails, uses local 1-Wire sensor

**Extra sensor response example:**
```json
{
  "temp_c": 21.5
}
```

### Configuration Validation

The application validates configuration on startup:

- ✅ All required fields present
- ✅ GPIO pins are valid integers
- ✅ Zone names are unique
- ❌ Does NOT validate GPIO pins are available
- ❌ Does NOT validate sensor IDs exist

---

## HTTP Extra Sensor API

For zones configured with `extra_sensor`, Thermos fetches temperature from an HTTP endpoint.

### Request Specification

**Method:** `GET`

**URL:** Configured in `config.json` under `extra_sensor`

**Timeout:** 3 seconds

**Headers:** None (default)

### Response Specification

**Status Code:** `200 OK`

**Content-Type:** `application/json`

**Body Schema:**
```json
{
  "temp_c": <float>
}
```

### Example Response

```json
{
  "temp_c": 21.5
}
```

### Temperature Units

- **Required:** Celsius (°C)
- **Range:** 3.0 - 37.0°C (safety limits)
- **Precision:** Any float precision accepted

### Error Handling

| Scenario | Behavior |
|----------|----------|
| HTTP timeout (>3s) | Fallback to local 1-Wire sensor |
| Non-200 status code | Fallback to local 1-Wire sensor |
| Invalid JSON | Fallback to local 1-Wire sensor |
| Missing `temp_c` field | Fallback to local 1-Wire sensor |
| Temp out of range | Trigger sensor power cycle |

### Sample Extra Sensor Implementation

**Python Flask:**
```python
from flask import Flask, jsonify
import random

app = Flask(__name__)

@app.route('/api/temperature')
def get_temperature():
    # Replace with actual sensor reading
    temp_c = 21.5
    return jsonify({'temp_c': temp_c})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
```

**Node.js Express:**
```javascript
const express = require('express');
const app = express();

app.get('/api/temperature', (req, res) => {
  // Replace with actual sensor reading
  const temp_c = 21.5;
  res.json({ temp_c });
});

app.listen(5000);
```

### Use Cases for Extra Sensor

1. **Remote Temperature Sensing:** Measure temperature in a different location than the thermostat
2. **Averaging Multiple Sensors:** External service averages readings from multiple sensors
3. **Virtual Temperature:** Calculate "feels like" temperature using humidity and other factors
4. **Testing:** Mock temperature responses for development

---

## Version Information

**Thermos Version:** 1.0.0
**HomeKit Protocol:** HAP (via HAP-python 4.9.1)
**Prometheus Exposition Format:** Text-based v0.0.4
**API Stability:** Beta (subject to change)

---

## Support

For issues or questions:
- GitHub Issues: [thermos/issues](https://github.com/username/thermos/issues)
- Documentation: See `docs/` directory
