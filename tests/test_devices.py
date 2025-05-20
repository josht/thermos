import unittest
from unittest.mock import MagicMock, patch, mock_open
import sys
import types
import json

# Mock hardware and external dependencies
sys.modules['RPi'] = MagicMock()
sys.modules['RPi.GPIO'] = MagicMock()
sys.modules['w1thermsensor'] = MagicMock()
sys.modules['redis'] = MagicMock()
sys.modules['pyhap'] = types.ModuleType('pyhap')
sys.modules['pyhap.accessory'] = types.ModuleType('pyhap.accessory')
sys.modules['pyhap.const'] = MagicMock()
sys.modules['pyhap.accessory_driver'] = MagicMock()
sys.modules['prometheus_client'] = MagicMock()
sys.modules['requests'] = MagicMock()

# Add dummy Accessory class to pyhap.accessory with run_at_interval
class DummyAccessory:
    def __init__(self, *args, **kwargs):
        # Set display_name to the second positional argument, as in pyhap
        self.display_name = args[1] if len(args) > 1 else kwargs.get('display_name', 'TestZone')
    def add_preload_service(self, *args, **kwargs):
        return MagicMock()
    @staticmethod
    def run_at_interval(interval):
        def decorator(func):
            return func
        return decorator
setattr(sys.modules['pyhap.accessory'], 'Accessory', DummyAccessory)

from devices import Thermostat, load_config

class TestThermostat(unittest.TestCase):
    @patch('devices.load_config')
    @patch('devices.redis.Redis')
    def test_init_sets_up_state_and_gpio(self, mock_redis, mock_load_config):
        mock_redis_instance = MagicMock()
        mock_redis.return_value = mock_redis_instance
        mock_redis_instance.exists.return_value = False
        mock_redis_instance.get.return_value = '{}'
        mock_load_config.return_value = {
            'relay_pin': 5,
            'temp_pin': 6,
            'temp_id': 'abc123',
            'extra_sensor': 'http://sensor.local'
        }
        t = Thermostat('driver', 'Zone1', redis_client=mock_redis_instance, config_path='dummy.json')
        self.assertEqual(t.relay_pin, 5)
        self.assertEqual(t.temp_pin, 6)
        self.assertEqual(t.display_name, 'Zone1')

    @patch('devices.load_config')
    @patch('devices.redis.Redis')
    def test_state_change_methods_update_redis(self, mock_redis, mock_load_config):
        mock_redis_instance = MagicMock()
        mock_redis.return_value = mock_redis_instance
        mock_redis_instance.get.return_value = json.dumps({})
        mock_redis_instance.exists.return_value = True
        mock_load_config.return_value = {'relay_pin': 1, 'temp_pin': 2, 'temp_id': 'abc'}
        t = Thermostat('driver', 'Zone2', redis_client=mock_redis_instance)
        t.display_name = 'Zone2'
        t.current_state_changed(1)
        state = json.loads(mock_redis_instance.set.call_args[0][1])
        self.assertEqual(state['current_state'], 1)
        t.target_state_changed(2)
        state = json.loads(mock_redis_instance.set.call_args[0][1])
        self.assertEqual(state['target_state'], 2)
        t.target_temp_changed(72)
        state = json.loads(mock_redis_instance.set.call_args[0][1])
        self.assertEqual(state['target_temp'], 72)

    def test_load_config_success_and_failure(self):
        config_json = '{"Zone1": {"relay_pin": 1, "temp_pin": 2, "temp_id": "abc"}}'
        with patch('builtins.open', mock_open(read_data=config_json)):
            result = load_config('Zone1', 'dummy.json')
            self.assertEqual(result['relay_pin'], 1)
        with patch('builtins.open', mock_open(read_data=config_json)):
            with self.assertRaises(KeyError):
                load_config('ZoneX', 'dummy.json')

if __name__ == "__main__":
    unittest.main()
