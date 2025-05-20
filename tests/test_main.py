import unittest
from unittest.mock import MagicMock, patch
import sys
import types

# Mock RPi, RPi.GPIO, w1thermsensor, and pyhap.accessory_driver for non-Raspberry Pi environments
sys.modules['RPi'] = MagicMock()
sys.modules['RPi.GPIO'] = MagicMock()
sys.modules['w1thermsensor'] = MagicMock()
sys.modules['pyhap'] = types.ModuleType('pyhap')
sys.modules['pyhap.accessory'] = types.ModuleType('pyhap.accessory')
sys.modules['pyhap.accessory_driver'] = MagicMock()

# Add dummy Bridge and Thermostat for import
class DummyBridge:
    def __init__(self, *args, **kwargs):
        pass
    def add_accessory(self, *args, **kwargs):
        pass
setattr(sys.modules['pyhap.accessory'], 'Bridge', DummyBridge)

from main import get_bridge, THERMOSTAT_ZONES

class TestGetBridge(unittest.TestCase):
    @patch('main.Thermostat')
    @patch('main.Bridge')
    def test_get_bridge_adds_correct_number_of_thermostats(self, MockBridge, MockThermostat):
        mock_driver = MagicMock()
        mock_bridge = MagicMock()
        MockBridge.return_value = mock_bridge
        MockThermostat.side_effect = lambda driver, name: f"Thermostat-{name}"

        bridge = get_bridge(mock_driver)

        # Check that Bridge was instantiated
        MockBridge.assert_called_once_with(mock_driver, 'ThermostatBridge')
        # Check that Thermostat was instantiated correct number of times
        self.assertEqual(MockThermostat.call_count, THERMOSTAT_ZONES)
        # Check that add_accessory was called correct number of times
        self.assertEqual(mock_bridge.add_accessory.call_count, THERMOSTAT_ZONES)
        # get_bridge should return the bridge
        self.assertEqual(bridge, mock_bridge)

if __name__ == "__main__":
    unittest.main()
