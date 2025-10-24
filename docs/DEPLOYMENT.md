# Thermos Deployment and Troubleshooting Guide

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Hardware Setup](#hardware-setup)
3. [Software Installation](#software-installation)
4. [Configuration](#configuration)
5. [Running the Application](#running-the-application)
6. [HomeKit Pairing](#homekit-pairing)
7. [Monitoring](#monitoring)
8. [Troubleshooting](#troubleshooting)
9. [Maintenance](#maintenance)

---

## Prerequisites

### Hardware Requirements

- **Raspberry Pi** (Model 3B+ or newer recommended)
- **MicroSD Card** (16GB+ recommended)
- **Power Supply** (5V 2.5A minimum)
- **DS18B20 Temperature Sensors** (1-Wire digital sensors)
- **Relay Module** (5V relay board, one channel per zone)
- **Resistors:** 4.7kΩ (for 1-Wire pull-up)
- **Jumper Wires**
- **Network Connection** (Ethernet or WiFi)

### Software Requirements

- **Operating System:** Raspberry Pi OS (Bullseye or newer)
- **Python:** 3.7+
- **Redis:** 6.0+
- **Docker** (optional, for containerized deployment)

### Network Requirements

- **mDNS:** Port 5353 UDP (for HomeKit discovery)
- **HomeKit:** Port 51826 TCP
- **Prometheus:** Port 8080 TCP
- **Redis:** Port 6379 TCP (localhost only)

---

## Hardware Setup

### 1. Temperature Sensor Wiring

**DS18B20 1-Wire Sensor:**

```
DS18B20 Pin  →  Raspberry Pi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
GND (Pin 1)  →  Ground
DQ (Pin 2)   →  GPIO 4 (configurable)
VDD (Pin 3)  →  GPIO 0 (VCC power control)
```

**Pull-up Resistor:**
- Connect 4.7kΩ resistor between DQ (data) and VDD (power)

**Diagram:**
```
         Raspberry Pi
         ┌─────────┐
GPIO 0 ──┤ VCC     │
         │         │
GPIO 4 ──┤ DATA    │
         │         │
GND    ──┤ GROUND  │
         └─────────┘
              │
         DS18B20 Sensor
         ┌─────────┐
         │  ┌───┐  │
    VDD ─┤1 │   │3 ├─ GND
         │  │DS │  │
    DQ  ─┤2 │18B│  │
         │  │20 │  │
         │  └───┘  │
         └─────────┘
            │
         4.7kΩ
            │
         ┌──┴──┐
         │ VDD │
         └─────┘
```

### 2. Relay Module Wiring

**Relay Connection:**

```
Relay Pin  →  Raspberry Pi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
VCC        →  3.3V or 5V
GND        →  Ground
IN1        →  GPIO 23 (zone 1, configurable)
IN2        →  GPIO 24 (zone 2, configurable)
...
```

**Relay Logic:**
- **LOW (0V) = Relay ON** (heating active)
- **HIGH (3.3V) = Relay OFF** (heating inactive)

### 3. Enable 1-Wire Interface

**Edit boot config:**
```bash
sudo nano /boot/config.txt
```

**Add line:**
```
dtoverlay=w1-gpio,gpiopin=4
```

**Reboot:**
```bash
sudo reboot
```

**Verify sensors detected:**
```bash
ls /sys/bus/w1/devices/
# Should show: 28-00000ab12345 (your sensor IDs)
```

### 4. Find Sensor IDs

```bash
ls /sys/bus/w1/devices/ | grep 28-
```

Output example:
```
28-00000ab12345
28-00000ab12346
28-00000ab12347
```

Use the part **after** `28-` in your config: `00000ab12345`

---

## Software Installation

### Method 1: Direct Installation (Recommended)

**1. Update system:**
```bash
sudo apt update && sudo apt upgrade -y
```

**2. Install dependencies:**
```bash
sudo apt install -y python3-pip python3-venv redis-server git
```

**3. Clone repository:**
```bash
cd ~
git clone https://github.com/username/thermos.git
cd thermos
```

**4. Create virtual environment:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**5. Install Python packages:**
```bash
pip install -r requirements.txt
```

**6. Install development dependencies (optional):**
```bash
pip install -r requirements-dev.txt
```

### Method 2: Docker Installation

**1. Install Docker:**
```bash
curl -sSL https://get.docker.com | sh
sudo usermod -aG docker $USER
```

**2. Clone repository:**
```bash
git clone https://github.com/username/thermos.git
cd thermos
```

**3. Build and run:**
```bash
docker-compose up -d
```

---

## Configuration

### 1. Create config.json

```bash
mkdir -p config
nano config/config.json
```

### 2. Configuration Template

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
    "temp_id": "00000ab12346"
  }
}
```

### 3. Configuration Fields

| Field | Description | Example |
|-------|-------------|---------|
| `Zone1` | Unique zone name (shown in HomeKit) | `"Bedroom"`, `"LivingRoom"` |
| `relay_pin` | GPIO pin (BCM) for heating relay | `23` |
| `temp_pin` | GPIO pin (BCM) for sensor data | `4` |
| `temp_id` | 1-Wire sensor ID (without `28-` prefix) | `"00000ab12345"` |
| `extra_sensor` | Optional HTTP endpoint for remote temp | `"http://192.168.1.100/temp"` |

### 4. Validate Configuration

```bash
python3 -c "import json; print(json.load(open('config/config.json')))"
```

---

## Running the Application

### Method 1: Direct Execution

**Run once:**
```bash
source venv/bin/activate
python main.py
```

**Run as systemd service:**

Create service file:
```bash
sudo nano /etc/systemd/system/thermos.service
```

Service configuration:
```ini
[Unit]
Description=Thermos Multi-Zone Thermostat
After=network.target redis.service

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/thermos
ExecStart=/home/pi/thermos/venv/bin/python /home/pi/thermos/main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl daemon-reload
sudo systemctl enable thermos
sudo systemctl start thermos
```

Check status:
```bash
sudo systemctl status thermos
```

View logs:
```bash
sudo journalctl -u thermos -f
```

### Method 2: Docker

**Start:**
```bash
docker-compose up -d
```

**View logs:**
```bash
docker-compose logs -f thermos
```

**Stop:**
```bash
docker-compose down
```

**Restart:**
```bash
docker-compose restart thermos
```

---

## HomeKit Pairing

### 1. Start Application

```bash
python main.py
```

### 2. Locate QR Code

Look for output like:
```
============================================================
Starting Thermos Multi-Zone Thermostat System
============================================================
[QR CODE DISPLAYED HERE]
Setup payload: X-HM://0023I8YMN3YYY
============================================================
```

### 3. Pair with Apple Device

**iPhone/iPad:**
1. Open **Home** app
2. Tap **+** (Add Accessory)
3. Tap **More Options**
4. Select **ThermostatBridge**
5. Tap **Add Anyway** (unsigned accessory warning)
6. Scan QR code OR enter setup code
7. Assign zones to rooms
8. Done!

### 4. Control Thermostats

- **Siri:** "Set bedroom temperature to 72 degrees"
- **Home App:** Adjust temperature sliders
- **Automations:** Create schedules and scenes

---

## Monitoring

### Prometheus Metrics

**Access metrics:**
```bash
curl http://localhost:8080/metrics
```

**Sample output:**
```
current_temperature{room="Zone1",heat_status="1"} 68.5
target_temperature{room="Zone1",heat_status="1"} 70.0
heat_status{room="Zone1"} 1
response_time{room="Zone1"} 0.023
reset_error_count{room="Zone1"} 0
```

### Grafana Dashboard

**1. Install Grafana:**
```bash
docker run -d -p 3000:3000 grafana/grafana
```

**2. Add Prometheus data source:**
- URL: `http://localhost:9090`

**3. Create dashboard with panels:**
- Current vs Target Temperature
- Heating Status Timeline
- Sensor Response Time
- Error Count

### Redis State Inspection

```bash
redis-cli
> GET Zone1
> KEYS *
> EXIT
```

---

## Troubleshooting

### Issue: No sensors found

**Symptoms:**
```
NoSensorFoundError: No 1-Wire temperature sensors found
```

**Solutions:**
1. Verify 1-Wire is enabled:
   ```bash
   lsmod | grep w1
   ```
   Should show: `w1_gpio`, `w1_therm`

2. Check sensor wiring (VDD, GND, DQ)

3. Verify sensors detected:
   ```bash
   ls /sys/bus/w1/devices/
   ```

4. Check 4.7kΩ pull-up resistor

5. Reboot:
   ```bash
   sudo reboot
   ```

### Issue: Temperature readings are -0.085°C or 185°F

**Symptoms:**
```
Temperature out of range - power cycling
```

**Solutions:**
1. **Bad wiring** - Check all connections
2. **Insufficient power** - Use dedicated 3.3V or 5V supply
3. **Pull-up resistor** - Verify 4.7kΩ between DQ and VDD
4. **Sensor failure** - Replace sensor

### Issue: Relay not switching

**Symptoms:**
- Heat status shows ON but relay stays OFF
- No clicking sound from relay

**Solutions:**
1. Check relay wiring to correct GPIO pin
2. Verify GPIO pin matches `relay_pin` in config
3. Test GPIO manually:
   ```python
   import RPi.GPIO as GPIO
   GPIO.setmode(GPIO.BCM)
   GPIO.setup(23, GPIO.OUT)
   GPIO.output(23, GPIO.LOW)  # Should hear click
   GPIO.output(23, GPIO.HIGH) # Should hear click
   ```
4. Check relay power supply (VCC, GND)
5. Test relay with LED/multimeter

### Issue: HomeKit pairing fails

**Symptoms:**
```
Unable to add accessory
```

**Solutions:**
1. **Check mDNS:** Ensure Avahi/Bonjour running
   ```bash
   sudo systemctl status avahi-daemon
   ```

2. **Port conflict:** Ensure port 51826 not in use
   ```bash
   sudo netstat -tuln | grep 51826
   ```

3. **Reset pairing:**
   ```bash
   rm config/accessory.state
   ```
   Restart application

4. **Firewall:** Allow port 51826 TCP
   ```bash
   sudo ufw allow 51826/tcp
   ```

5. **Network:** Ensure Pi and iPhone on same network

### Issue: Redis connection error

**Symptoms:**
```
redis.ConnectionError: Error 111 connecting to localhost:6379
```

**Solutions:**
1. Start Redis:
   ```bash
   sudo systemctl start redis
   ```

2. Enable Redis on boot:
   ```bash
   sudo systemctl enable redis
   ```

3. Check Redis status:
   ```bash
   sudo systemctl status redis
   ```

### Issue: High sensor response time

**Symptoms:**
```
response_time{room="Zone1"} 5.2
```

**Solutions:**
1. **Too many devices on 1-Wire bus** - Split across multiple GPIO pins
2. **Long cable runs** - Use shorter cables (<3 meters ideal)
3. **Interference** - Route away from power cables
4. **Bad pull-up** - Use proper 4.7kΩ resistor

### Issue: Frequent sensor resets

**Symptoms:**
```
reset_error_count increasing rapidly
```

**Solutions:**
1. **Power supply** - Inadequate or noisy power
2. **Wiring** - Loose connections or damaged cables
3. **Sensor failure** - Replace sensor
4. **EMI** - Move away from motors/relays
5. **Check logs:**
   ```bash
   sudo journalctl -u thermos | grep "power cycling"
   ```

### Debug Mode

**Enable debug logging:**

Edit `main.py`:
```python
logging.basicConfig(
    level=logging.DEBUG,  # Changed from INFO
    format="[%(module)s] %(asctime)s %(message)s",
    datefmt='%Y-%m-%d %H:%M:%S'
)
```

Restart application to see verbose output.

---

## Maintenance

### Regular Tasks

**Weekly:**
- Check logs for errors
- Verify all zones responding
- Test HomeKit control

**Monthly:**
- Review Prometheus metrics for anomalies
- Check sensor response times
- Clean relay contacts if clicking sounds weak

**Yearly:**
- Update software:
  ```bash
  git pull
  pip install -r requirements.txt --upgrade
  ```
- Replace sensors if readings unstable
- Test backup/restore procedure

### Backup

**Configuration backup:**
```bash
cp config/config.json config/config.json.backup
```

**Full backup:**
```bash
tar -czf thermos-backup-$(date +%Y%m%d).tar.gz \
    config/ main.py devices.py requirements.txt
```

### Updates

**Update application:**
```bash
git pull
pip install -r requirements.txt --upgrade
sudo systemctl restart thermos
```

**Update system:**
```bash
sudo apt update && sudo apt upgrade -y
sudo reboot
```

---

## Performance Tuning

### Reduce Logging

Change `INFO` to `WARNING` in `main.py`:
```python
logging.basicConfig(level=logging.WARNING, ...)
```

### Optimize Redis

Edit `/etc/redis/redis.conf`:
```
save ""  # Disable snapshots if not needed
appendonly no  # Disable AOF if not needed
```

### Reduce CPU Usage

Increase run interval in `devices.py`:
```python
@Accessory.run_at_interval(10)  # Changed from 6 seconds
```

---

## Security Recommendations

1. **Change Redis password:**
   ```bash
   redis-cli CONFIG SET requirepass "your_password"
   ```
   Update `devices.py` with password.

2. **Firewall rules:**
   ```bash
   sudo ufw default deny incoming
   sudo ufw allow ssh
   sudo ufw allow 51826/tcp  # HomeKit
   sudo ufw enable
   ```

3. **Disable external Redis access:**
   Edit `/etc/redis/redis.conf`:
   ```
   bind 127.0.0.1
   ```

4. **Keep software updated:**
   ```bash
   sudo apt update && sudo apt upgrade -y
   ```

---

## Support

**Logs Location:**
- Systemd: `sudo journalctl -u thermos -f`
- Docker: `docker-compose logs -f`

**Common Log Files:**
- `/var/log/syslog` - System messages
- `/var/log/redis/redis-server.log` - Redis logs

**Get Help:**
- GitHub Issues: [thermos/issues](https://github.com/username/thermos/issues)
- Documentation: See `docs/` directory
- API Reference: `docs/API.md`
