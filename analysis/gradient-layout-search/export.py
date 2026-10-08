"""Full-precision private acoustic-coordinate and port-assignment exports."""
import csv
import json
from core import OUT


def main():
    selection=json.loads((OUT/'selection.json').read_text())
    for name in selection['finalists']:
        record=json.loads((OUT/(name+'.json')).read_text())
        with (OUT/(name+'-coordinates.csv')).open('w',newline='') as handle:
            writer=csv.writer(handle,lineterminator='\n');writer.writerow(['microphone_index','x_mm','y_mm','z_mm','module_yaw_deg','controller_port','route_screen_mm'])
            for i,(p,yaw,route) in enumerate(zip(record['positions_mm'],record['module_yaw_deg'],record['physical']['cables'])):
                writer.writerow([i+1,*p,yaw,route['controller_port'],route['route_screen_mm']])
        print('exported',name,flush=True)


if __name__=='__main__':main()
