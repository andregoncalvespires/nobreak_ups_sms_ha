"""Constants for the Nobreak (serial UPS) integration."""

DOMAIN = "sms_nobreak"

CONF_MODEL = "model"
CONF_SERIAL_PORT = "serial_port"
CONF_BAUDRATE = "baudrate"
CONF_CAPACITY_VA = "capacity_va"
CONF_POWER_FACTOR = "power_factor"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_BATTERY_LOW = "battery_voltage_low"
CONF_BATTERY_HIGH = "battery_voltage_high"

# Entries created before the model selection existed were all SMS PRO 700VA.
DEFAULT_MODEL = "sms_pro_700va"

DEFAULT_BAUDRATE = 2400
DEFAULT_CAPACITY_VA = 700
DEFAULT_POWER_FACTOR = 0.7
DEFAULT_SCAN_INTERVAL = 5  # seconds

MANUAL_ENTRY_VALUE = "__manual__"
