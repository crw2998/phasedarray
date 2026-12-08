"""Bind cached solid checks to the exact poses, routes and hardware assumptions."""
import hashlib
import json
from pathlib import Path

HARDWARE_PATH = Path(__file__).with_name('hardware_constraints.json')


def solid_input_fingerprint(candidate, cable_report, cable_radius=None, plug_radius=None):
    hardware = json.loads(HARDWARE_PATH.read_text())
    if cable_radius is None:
        cable_radius = hardware['cables']['strict_screen_cable_radius_mm']
    if plug_radius is None:
        plug_radius = hardware['cables']['strict_screen_connector_departure_radius_mm']
    payload = {
        'schema_version': 1,
        'positions_mm': [[float(v) for v in p] for p in candidate['positions_mm']],
        'module_yaw_deg': list(map(float, candidate['module_yaw_deg'])),
        'controller_bottom_face_xyz_mm': list(map(float, candidate.get(
            'controller_bottom_face_xyz_mm', hardware['controller']['bottom_face_xyz_default']))),
        'cables': [{'controller_port': route['controller_port'],
                    'polyline_xyz_mm': [[float(v) for v in point]
                                        for point in route['polyline_xyz_mm']],
                    'route_screen_mm': float(route['route_screen_mm'])}
                   for route in cable_report['cables']],
        'hardware_constraints': hardware,
        'cable_radius_mm': float(cable_radius),
        'plug_departure_radius_mm': float(plug_radius),
        'required_body_clearance_mm': 1.,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()
