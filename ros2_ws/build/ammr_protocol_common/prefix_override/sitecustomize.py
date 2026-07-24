import sys
if sys.prefix == '/usr':
    sys.real_prefix = sys.prefix
    sys.prefix = sys.exec_prefix = '/home/supernode30/mcs_system/ros2_ws/install/ammr_protocol_common'
