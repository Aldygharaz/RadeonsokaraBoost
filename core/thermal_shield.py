# Source Generated with Decompyle++
# File: thermal_shield.pyc (Python 3.11)

'''
core/thermal_shield.py
Thermal Throttling Early Warning Shield.
Memantau ambang batas suhu Ryzen 7 3700X dan Radeon RX 6700XT secara live:
- Memberikan sinyal peringatan dini sebelum CPU mencapai 85°C atau GPU mencapai 85°C (Hotspot 95°C)
- Mencegah penurunan clock otomatis akibat thermal throttling di tengah match.
'''

def evaluate_thermal_status(cpu_temp_c = None, gpu_temp_c = None):
    '''
    Evaluasi kesehatan termal hardware real-time.
    '''
    if cpu_temp_c is None and gpu_temp_c is None:
        return {
            'status': 'THERMAL SENSOR STANDBY',
            'color': '#64748B',
            'message': 'Sensor suhu standby / belum tersedia.',
            'level': 'OPTIMAL',
            'cpu_temp': None,
            'gpu_temp': None,
            'gpu_sensor_available': False,
            'cpu_sensor_available': False }

    cpu_val = cpu_temp_c if cpu_temp_c is not None else 0.0
    gpu_val = gpu_temp_c if gpu_temp_c is not None else 0.0

    is_cpu_throttling = cpu_temp_c is not None and cpu_val >= 85
    is_cpu_warning = cpu_temp_c is not None and cpu_val >= 78
    is_gpu_throttling = gpu_temp_c is not None and gpu_val >= 86
    is_gpu_warning = gpu_temp_c is not None and gpu_val >= 78

    cpu_str = f"{cpu_val:.0f}°C" if cpu_temp_c is not None else "N/A"
    gpu_str = f"{gpu_val:.0f}°C" if gpu_temp_c is not None else "N/A"

    gpu_available = gpu_temp_c is not None
    cpu_available = cpu_temp_c is not None

    if is_cpu_throttling or is_gpu_throttling:
        status = 'THERMAL THROTTLING RISK'
        color = '#DC2626'
        message = f'''Suhu Kritis! CPU {cpu_str} | GPU {gpu_str} (Risiko Downclocking 500MHz)'''
        level = 'CRITICAL'
    elif is_cpu_warning or is_gpu_warning:
        status = 'HIGH TEMPERATURE'
        color = '#D97706'
        message = f'''Suhu Meningkat: CPU {cpu_str} | GPU {gpu_str} (Pastikan Sirkulasi Fan Lancar)'''
        level = 'WARNING'
    elif not gpu_available:
        status = 'OPTIMAL THERMAL HEADROOM'
        color = '#059669'
        message = f'''CPU {cpu_str} Dingin | GPU Sensor N/A (Thermal Shield Standby)'''
        level = 'OPTIMAL'
    else:
        status = 'OPTIMAL THERMAL HEADROOM'
        color = '#059669'
        message = f'''Suhu Dingin: CPU {cpu_str} | GPU {gpu_str} (100% Boost Clock Sustained)'''
        level = 'OPTIMAL'

    return {
        'status': status,
        'color': color,
        'message': message,
        'level': level,
        'cpu_temp': cpu_temp_c,
        'gpu_temp': gpu_temp_c,
        'gpu_sensor_available': gpu_available,
        'cpu_sensor_available': cpu_available }

