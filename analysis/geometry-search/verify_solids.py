"""Independent OpenCASCADE cross-check of shortlisted positions and cable polylines.

Uses the same documented conservative dimensions, but solid intersections and
Euclidean clearances rather than the searcher's polygon SAT implementation.
Run with FreeCAD's Python libraries available; this is optional, not a harness
runtime dependency. It does not qualify unknown printed mounts or cable bends.
"""
import argparse
import json
import math
from pathlib import Path
import FreeCAD as App
import Part
from inputs_fingerprint import solid_input_fingerprint

HERE = Path(__file__).resolve().parent
H = json.loads((HERE / 'hardware_constraints.json').read_text())
V = App.Vector


def prism(corners, low, high):
    points = [V(x, y, low) for x, y in corners]
    return Part.Face(Part.makePolygon(points + [points[0]])).extrude(V(0, 0, high-low))


def local_prism(bounds, point, yaw, low, high):
    # Written independently of physical.py. Acoustic port is the pose datum.
    (x0, x1), (y0, y1) = bounds
    a, b = H['module']['acoustic_port_local_xy']
    co, si = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    corners = [(point[0]+co*(x-a)+si*(y-b),
                point[1]+si*(x-a)-co*(y-b))
               for x, y in ((x0,y0), (x1,y0), (x1,y1), (x0,y1))]
    return prism(corners, point[2]+low, point[2]+high)


def axis_prism(x, y, z):
    return prism([(x[0],y[0]), (x[1],y[0]), (x[1],y[1]), (x[0],y[1])], *z)


def capsule(start, end, radius):
    a, b = V(*start), V(*end)
    direction = b-a
    if direction.Length < 1e-8:
        return Part.makeSphere(radius, a)
    return Part.makeCylinder(radius, direction.Length, a, direction).fuse(
        Part.makeSphere(radius, a)).fuse(Part.makeSphere(radius, b))


def verify(candidate, cable_report, cable_radius=None, plug_radius=None):
    if cable_radius is None:
        cable_radius = H['cables']['strict_screen_cable_radius_mm']
    if plug_radius is None:
        plug_radius = H['cables']['strict_screen_connector_departure_radius_mm']
    if len(candidate['positions_mm']) != 8 or len(candidate['module_yaw_deg']) != 8 or len(cable_report['cables']) != 8:
        raise ValueError('Solid check requires eight poses and eight matching cable routes')
    modules = []
    module_config = H['module']
    thickness = module_config['pcb_thickness']
    for point, yaw in zip(candidate['positions_mm'], candidate['module_yaw_deg']):
        board = local_prism(H['module']['pcb_local_xy_bounds'], point, yaw, -thickness, 0)
        small = local_prism(H['module']['pcb_local_xy_bounds'], point, yaw, -thickness-module_config['maximum_other_component_height_below_component_face'], -thickness)
        jack = local_prism(H['module']['rj45_body_local_xy_bounds'], point, yaw, -thickness-module_config['rj45_height_below_component_face'], -thickness)
        modules.append(board.fuse(small).fuse(jack))
    controller_config = H['controller']
    x, y, z = candidate.get('controller_bottom_face_xyz_mm', controller_config['bottom_face_xyz_default'])
    half_x, half_y = [v/2 for v in controller_config['size_xy']]
    controller_low = z-controller_config['pcb_thickness']-controller_config['conservative_component_height_below_component_face']
    controller = axis_prism([x-half_x,x+half_x], [y-half_y,y+half_y], [controller_low,z])
    antenna = H['controller']['antenna_expanded_box_relative_bottom']
    antenna = axis_prism([x+v for v in antenna['x']], [y+v for v in antenna['y']],
                         [z+v for v in antenna['z']])
    checks = []

    def no_contact(name, a, b, clearance=0):
        volume = a.common(b).Volume
        distance = a.distToShape(b)[0]
        checks.append({'check':name, 'passed':volume < 1e-7 and distance+1e-6 >= clearance,
                       'intersection_mm3':volume, 'distance_mm':distance,
                       'required_clearance_mm':clearance})

    for i, module in enumerate(modules):
        for j in range(i):
            no_contact(f'module_{i}_module_{j}', module, modules[j], 1)
        no_contact(f'module_{i}_controller', module, controller, 1)
        no_contact(f'module_{i}_antenna_exclusion', module, antenna, 1)
        point = candidate['positions_mm'][i]
        opening = Part.makeCylinder(module_config['acoustic_vertical_clearance_radius'], 500, V(point[0], point[1], point[2]+.02))
        for j, other in enumerate(modules):
            if i != j:
                no_contact(f'opening_{i}_module_{j}', opening, other)
        no_contact(f'opening_{i}_controller', opening, controller)
    cable_tubes = []
    for i, route in enumerate(cable_report['cables']):
        vertices = route['polyline_xyz_mm']
        tubes = []
        for segment in range(3):
            tube = capsule(vertices[segment], vertices[segment+1], cable_radius if segment == 1 else plug_radius)
            tubes.append(tube)
            # The matching connector body intersects its plug's mouth by design.
            for j, module in enumerate(modules):
                if segment == 2 and i == j:
                    continue
                no_contact(f'cable_{i}_segment_{segment}_module_{j}', tube, module)
            if segment != 0:
                no_contact(f'cable_{i}_segment_{segment}_controller', tube, controller)
            no_contact(f'cable_{i}_segment_{segment}_antenna_exclusion', tube, antenna)
        cable_tubes.append(tubes)
    for i, point in enumerate(candidate['positions_mm']):
        opening = Part.makeCylinder(module_config['acoustic_vertical_clearance_radius'], 500, V(point[0], point[1], point[2]+.02))
        for j, tubes in enumerate(cable_tubes):
            for segment, tube in enumerate(tubes):
                no_contact(f'opening_{i}_cable_{j}_segment_{segment}', opening, tube)
    crossings = []
    for i, tubes in enumerate(cable_tubes):
        for j in range(i):
            for a, tube in enumerate(tubes):
                for b, other in enumerate(cable_tubes[j]):
                    volume = tube.common(other).Volume
                    if volume > 1e-7:
                        crossings.append({'cable_a':i, 'segment_a':a, 'cable_b':j, 'segment_b':b, 'overlap_mm3':volume})
    return {'method':'Independent OpenCASCADE solid intersections and Euclidean distances',
            'input_fingerprint_sha256':solid_input_fingerprint(candidate, cable_report, cable_radius, plug_radius),
            'freecad_version':list(App.Version()),
            'passed':all(c['passed'] for c in checks), 'checks':checks,
            'cable_radius_mm':cable_radius, 'plug_departure_radius_mm':plug_radius,
            'cable_crossings_requiring_routing_review':crossings,
            'limitations':['Same documented conservative envelopes as the search; independent intersection algorithm.',
                           'No printed mounts or actual plugs/bend arcs; listed cable-to-cable crossings need final routing.',
                           'Fixed upward-facing modules; no acoustic diffraction or RF qualification.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('geometry', type=Path)
    parser.add_argument('cable_report', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    candidate = json.loads(args.geometry.read_text())
    report = verify(candidate, json.loads(args.cable_report.read_text()))
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    failures = [c for c in report['checks'] if not c['passed']]
    print(json.dumps({'passed':report['passed'], 'checks':len(report['checks']), 'failures':failures}, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
