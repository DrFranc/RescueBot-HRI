#!/usr/bin/env python3
"""Regenerate the committed Gazebo world and ArUco textures using OpenCV."""
from math import cos, pi, sin
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2


ROOT = Path(__file__).resolve().parents[1]
MARKERS = (
    ('V01', 1, 2.60, 0.45, 0.34, -pi / 2),
    ('V02', 2, -0.90, 2.40, 0.34, 0.0),
    ('H01', 10, -2.60, -0.25, 0.34, pi / 2),
    ('H02', 11, 0.60, -2.45, 0.34, pi),
)


def box(name, xyz, size, color, yaw=0):
    pose = ' '.join(f'{value:.6f}' for value in (*xyz, 0, 0, yaw))
    dimensions = ' '.join(str(value) for value in size)
    return f'''<model name="{name}">
  <static>true</static><pose>{pose}</pose>
  <link name="structure">
    <collision name="solid"><geometry><box><size>{dimensions}</size></box></geometry></collision>
    <visual name="surface">
      <geometry><box><size>{dimensions}</size></box></geometry>
      <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material>
    </visual>
  </link>
</model>'''


def marker_model(label, x, y, z, yaw):
    # The face normal points along local -Y. The board sits behind the
    # textured plane, so depth samples resolve to the visible marker plane.
    backing_x = x - 0.031 * sin(yaw)
    backing_y = y + 0.031 * cos(yaw)
    board = box(label + '_stand', (backing_x, backing_y, z / 2),
                (0.28, 0.06, z), '0.35 0.34 0.33 1', yaw)
    back = box(label + '_back', (backing_x, backing_y, z),
               (0.55, 0.06, 0.55), '0.91 0.91 0.91 1', yaw)
    face = f'''<model name="{label}_marker">
  <static>true</static><pose>{x} {y} {z} {pi / 2:.9f} 0 {yaw:.9f}</pose>
  <link name="sign">
    <visual name="marker">
      <cast_shadows>false</cast_shadows>
      <geometry><plane><normal>0 0 1</normal><size>0.54 0.54</size></plane></geometry>
      <material><script>
        <uri>model://ruins_waffle/materials/scripts</uri>
        <uri>model://ruins_waffle/materials/textures</uri>
        <name>RescueBot/{label}</name>
      </script></material>
    </visual>
  </link>
</model>'''
    return board, back, face


def write_text(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding='utf-8', newline='\n')


def main():
    concrete = '0.52 0.49 0.44 1'
    fallen = '0.45 0.37 0.32 1'
    world = ET.fromstring('''<sdf version="1.6"><world name="ruins">
      <gravity>0 0 -9.81</gravity>
      <physics name="rescuebot_ode" type="ode">
        <max_step_size>0.001</max_step_size><real_time_update_rate>1000</real_time_update_rate>
      </physics>
      <scene><ambient>0.63 0.63 0.63 1</ambient><background>0.38 0.42 0.48 1</background><shadows>false</shadows></scene>
      <light name="daylight" type="directional">
        <diffuse>0.8 0.8 0.8 1</diffuse><specular>0.05 0.05 0.05 1</specular>
        <cast_shadows>false</cast_shadows><direction>-0.4 -0.6 -1</direction>
      </light>
      <gui><camera name="overview"><pose>8 -9 10 0 0.72 2.3</pose></camera></gui>
    </world></sdf>''')
    models = [
        box('floor_slab', (0, 0, -0.10), (10.4, 8.9, 0.20), '0.31 0.33 0.35 1'),
        box('north_wall', (0, 4.25, 0.55), (10.2, 0.22, 1.10), concrete),
        box('south_wall', (0, -4.25, 0.62), (10.2, 0.22, 1.24), concrete),
        box('east_wall', (5, 0, 0.65), (0.22, 8.5, 1.30), concrete),
        box('west_wall', (-5, 0, 0.50), (0.22, 8.5, 1.00), concrete),
        box('north_passage_west', (1.95, 2.95, 0.44), (0.21, 2.45, 0.88), concrete),
        box('north_passage_east', (3.10, 2.95, 0.48), (0.21, 2.45, 0.96), concrete),
        box('west_partition', (-3.6, 1.25, 0.42), (2.1, 0.24, 0.84), concrete, 0.15),
        box('south_partition', (2.8, -3.28, 0.36), (2.5, 0.26, 0.72), concrete, -0.10),
        box('central_concrete', (1.25, -0.95, 0.21), (0.63, 0.53, 0.42), fallen, 0.27),
        box('broken_beam', (-1.55, 1.02, 0.17), (0.75, 0.31, 0.34), fallen, -0.46),
        box('east_debris', (3.87, -0.72, 0.16), (0.53, 0.43, 0.32), fallen, 0.43),
        box('northwest_debris', (-3.11, 3.16, 0.20), (0.62, 0.78, 0.40), fallen, -0.19),
        box('southwest_debris', (-3.55, -2.75, 0.23), (0.82, 0.52, 0.46), fallen, 0.66),
        box('south_debris', (-0.70, -3.47, 0.16), (0.64, 0.47, 0.32), fallen, -0.3),
    ]
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker_root = ROOT / 'models' / 'ruins_waffle' / 'materials'
    textures = marker_root / 'textures'
    textures.mkdir(parents=True, exist_ok=True)
    scripts = []
    for label, identifier, x, y, z, yaw in MARKERS:
        models.extend(marker_model(label, x, y, z, yaw))
        if hasattr(cv2.aruco, 'generateImageMarker'):
            image = cv2.aruco.generateImageMarker(dictionary, identifier, 288)
        else:
            image = cv2.aruco.drawMarker(dictionary, identifier, 288)
        image = cv2.copyMakeBorder(image, 84, 84, 84, 84, cv2.BORDER_CONSTANT, value=255)
        if not cv2.imwrite(str(textures / f'{label}.png'), image):
            raise RuntimeError(f'Could not write marker {label}')
        scripts.append(f'''material RescueBot/{label}
{{
  technique
  {{
    pass
    {{
      lighting off
      cull_hardware none
      cull_software none
      texture_unit
      {{
        texture {label}.png
        filtering none
      }}
    }}
  }}
}}
''')
    write_text(marker_root / 'scripts' / 'ruins_markers.material', '\n'.join(scripts))
    world.find('world').extend(ET.fromstring(model) for model in models)
    ET.indent(world)
    write_text(ROOT / 'worlds' / 'ruins_world.world',
               '<?xml version="1.0"?>\n<!-- Generated by scripts/generate_ruins.py. -->\n'
               + ET.tostring(world, encoding='unicode') + '\n')


if __name__ == '__main__':
    main()
