"""Offline Gazebo Classic industrial park. GAZEBO_MODEL_PATH must contain fleet/art.

All collision envelopes and generated structures share ENU map coordinates in metres.
Visual meshes and OpenCV 4x4_50 calibration targets live in the local resource bundle.
"""
from math import pi, sin, cos
from xml.sax.saxutils import quoteattr
import re

# Georeferenced templates are separated from active incidents. No victim is
# baked into the static scene, even when a preset has been used previously.
_SITES = (
    ('V01', -8., 6., -1.30), ('V02', 9., 8., -1.75),
    ('V03', -7., -9., 0.), ('V04', 7., -7., pi),
    ('H01', -19., -5., 0.), ('H02', 19., 12., -pi/2),
)


def sites():
    return [dict(id=k, x=x, y=y, yaw=yaw) for k, x, y, yaw in _SITES]


# x, y, width, depth, yaw, height, construction. Every footprint intersects
# the 47 cm laser slice. The two central streets are kept open at deployment.
_PLOTS = (
    (0, 19.8, 50, .4, 0, 1.8, 'wall'),
    (0, -19.8, 50, .4, 0, 1.8, 'wall'),
    (-24.8, 0, 39.2, .4, pi/2, 1.8, 'wall'),
    (24.8, 0, 39.2, .4, pi/2, 1.8, 'wall'),
    (-13, 17, 18, 1, 0, 6.7, 'office'),
    (-21.6, 10.7, 11.6, .8, pi/2, 4.6, 'office'),
    (-16.6, 4.1, 8, .65, 0, 3.4, 'office'),
    (-4.6, 14, 5, .6, pi/2, 3.5, 'office'),
    (-12.7, 11.5, 7.4, .46, 0, 2.8, 'partition'),
    (-15.8, 8.4, 2.2, .5, pi/2, 2.3, 'partition'),
    (-7, 12.4, 3.0, 2.0, .4, 2.5, 'rubble'),
    (-4.9, 7.6, 3.6, .7, 1.37, .9, 'girder'),
    (-18.8, 13.4, 2.6, 2.4, .5, 1.5, 'rubble'),
    (-11.5, 6.4, 2.3, 1.5, -.54, .9, 'rubble'),
    (13, 17.5, 18, 1.1, 0, 5.7, 'shed'),
    (21.7, 10.8, 12.3, .65, pi/2, 5.7, 'shed'),
    (4.9, 13.8, 6.4, .6, pi/2, 5.7, 'shed'),
    (7.8, 13.8, 3.5, 3.5, 0, 5.6, 'silo'),
    (12.9, 13.8, 3.5, 3.5, 0, 5.2, 'silo'),
    (15.8, 8.7, 2, 2, .2, 1.35, 'drums'),
    (12.9, 5.4, 3.9, 1.8, -.24, 1.95, 'container'),
    (19.7, 4.5, 2.4, 2, .04, 1.6, 'rubble'),
    (5.1, 4.2, 3.25, .6, .15, .8, 'barrier'),
    (-20.3, -11.3, 6.5, 2.2, 1.35, 2.5, 'container'),
    (-14.4, -11.9, 4.8, 2.4, -.42, 1.8, 'rubble'),
    (-12.8, -7.8, 5.8, .83, .38, .9, 'girder'),
    (-13.9, -4.5, 4.1, 2, -.25, 1.45, 'car'),
    (-8.2, -4.9, 4.1, 2.2, -.4, 2.3, 'rubble'),
    (-7.35, -12.2, 3.6, .6, .08, .85, 'barrier'),
    (-18.6, -17, 7.3, 2.6, 0, 2.6, 'container'),
    (5.2, -11.9, 4.4, .6, pi/2, 2.6, 'pipe'),
    (8.1, -3.6, 6.5, .65, 0, 2.2, 'pipe'),
    (10.3, -9, 7, 1.7, pi/2, 2.3, 'container'),
    (14.4, -6.9, 7.2, .74, pi/2, 3.45, 'pipe'),
    (18.6, -12, 7.8, .7, pi/2, 3.35, 'pipe'),
    (20.2, -4, 5.2, 2.5, 0, 2.5, 'container'),
    (14.3, -14.4, 3, 1.6, .31, 1.3, 'rubble'),
    (21.85, -10.65, 2.35, 2.35, 0, 4.3, 'silo'),
    (19, -17.5, 6.4, 1.1, 0, 1.7, 'partition'),
    (8, -16.8, 4.7, 2.2, .07, 2.45, 'ambulance'),
    (-8.7, -17.2, 5.65, 3.3, 0, 3.2, 'tent'),
)


def obstacles():
    return [list(plot[:6]) for plot in _PLOTS]


def incident_obstacles(kind, x, y, yaw=0):
    """Sensor and bumper footprints in world coordinates, like obstacles().

    The marker is the event origin. The seated person or pair of drums
    sits to its right. Keep their collision envelopes in the laser slice.
    """
    if kind == 'block':
        return [[x, y, 2.8, 1., yaw, 1.05]]
    c, s = cos(yaw), sin(yaw)
    boxes = [[x-.05*c, y-.05*s, .16, .82, yaw, 1.16]]
    if kind == 'victim':
        dx, dy, w, d, angle, height = .12, -.91, 1.15, .77, 0., .98
    else:
        dx, dy, w, d, angle, height = -.49, -.72, 1.33, .75, -.72, 1.08
    boxes.append([x+dx*c-dy*s, y+dx*s+dy*c, w, d, yaw+angle, height])
    return boxes


def _v(numbers):
    return ' '.join(f'{n:.7g}' for n in numbers)


def _mesh(name):
    # COLLADA batches thousands of pieces into a few material groups. Never
    # use these faceted render meshes for physics or the laser collision pass.
    return (f'<visual name="{name}"><cast_shadows>false</cast_shadows><geometry>'
            f'<mesh><uri>model://industrial_park/meshes/{name}.dae</uri></mesh>'
            '</geometry></visual>')


def _box(n, pose, size, color=''):
    g = f'<pose>{_v(pose)}</pose><geometry><box><size>{_v(size)}</size></box></geometry>'
    if not color:
        return f'<collision name="collision_{n}">{g}</collision>'
    c = _v([int(color[i:i+2], 16)/255. for i in (0,2,4)]) + ' 1'
    return (f'<visual name="visual_{n}">{g}<cast_shadows>false</cast_shadows>'
            f'<material><ambient>{c}</ambient><diffuse>{c}</diffuse></material></visual>')


def _sign(tag, overhead):
    size = 1.15 if overhead else .85
    pose = (0,0,1.18,0,0,0) if overhead else (0,0,.73,pi/2,0,pi/2)
    return f"""<visual name="tag_{'top' if overhead else 'face'}">
        <pose>{_v(pose)}</pose>
        <cast_shadows>false</cast_shadows>
        <geometry><plane><normal>0 0 1</normal><size>{size} {size}</size></plane></geometry>
        <material><script>
            <uri>model://industrial_park/materials/scripts</uri>
            <uri>model://industrial_park/materials/textures</uri>
            <name>Park/Tag{tag}</name>
        </script></material></visual>"""


def incident(kind, name, x, y, yaw=0):
    """SDF model for /spawn_entity. Set the service's initial pose to match."""
    wrapped = f'<sdf version="1.6"><model name={quoteattr(str(name))}><static>true</static>'
    geom = []
    if kind == 'block':
        geom.append(_mesh('block'))
    else:
        match = re.search(r'[VvHh](\d+)', str(name)) or re.search(r'(\d+)', str(name))
        tag = int(match[1]) if match else (1 if kind == 'victim' else 10)
        if str(name).upper().startswith('H') and tag in (1,2):
            tag += 9
        if not 0 <= tag < 50:
            raise ValueError(f'No DICT_4X4_50 tag {tag}')
        if kind == 'victim':
            geom.append(_mesh('casualty1' if tag % 2 else 'casualty2'))
        else:
            geom.append(_mesh('fire' if kind == 'fire' else 'hazard'))
        geom += [_box('post',(-.09,0,.58,0,0,0),(.1,.1,1.16),'475262'),
                 _box('stand',(-.03,0,.73,0,0,0),(.04,.86,.86),'ebebec'),
                 _box('cap',(0,0,1.167,0,0,0),(1.16,1.16,.014),'f2f2f2'),
                 _sign(tag,False), _sign(tag,True)]
    for j, (cx,cy,w,d,angle,h) in enumerate(incident_obstacles(kind, 0, 0)):
        geom.append(_box(j, (cx,cy,h/2,0,0,angle), (w,d,h)))
    if kind == 'block':
        wrapped=wrapped.replace('<static>true','<static>false')
        geom.insert(0,'<gravity>false</gravity><kinematic>true</kinematic>')
    return (wrapped + f'<pose>{_v((x,y,0,0,0,yaw))}</pose><link name="event">' +
            ''.join(geom) + '</link></model></sdf>')


def _camera(name):
    air = name == 'uav'
    w,h,hz,fov = (480,360,6,1.38) if air else (400,300,7,1.35)
    pose = (0,0,-.16,0,pi/2,0) if air else (.34,0,.74,0,0,0)
    return f"""<sensor name="{name}_rgb" type="camera">
    <pose>{_v(pose)}</pose><always_on>true</always_on><update_rate>{hz}</update_rate>
    <camera><horizontal_fov>{fov}</horizontal_fov>
        <image><width>{w}</width><height>{h}</height><format>R8G8B8</format></image>
        <clip><near>0.06</near><far>80</far></clip>
    </camera>
    <plugin name="{name}_video" filename="libgazebo_ros_camera.so">
        <ros><namespace>/{name}</namespace></ros><camera_name>camera</camera_name>
        <frame_name>{name}_camera_optical_frame</frame_name>
    </plugin></sensor>"""


def _lidar(name):
    return f"""<sensor name="{name}_lidar" type="ray">
    <pose>0 0 0.47 0 0 0</pose>
    <always_on>true</always_on><update_rate>10</update_rate>
    <ray>
        <scan><horizontal><samples>360</samples><resolution>1</resolution>
            <min_angle>-3.14159265</min_angle><max_angle>3.14159265</max_angle></horizontal></scan>
        <range><min>0.12</min><max>16.0</max><resolution>0.015</resolution></range>
    </ray>
    <plugin name="{name}_scan" filename="libgazebo_ros_ray_sensor.so">
        <ros><namespace>/{name}</namespace><remapping>~/out:=/{name}/scan</remapping></ros>
        <output_type>sensor_msgs/LaserScan</output_type><frame_name>{name}_scan</frame_name>
    </plugin></sensor>"""


# 车头推障臂，收起姿态。部件 (中心, 尺寸, 颜色)，车体坐标，单位米。
# 位置低于激光平面，也在相机视野下沿之外，不影响两路传感器。只有外观，不增加碰撞体。
ARM = {
    'base': [((.18,.43,.27),(.62,.05,.09),'303c40'), ((.18,-.43,.27),(.62,.05,.09),'303c40'),
             ((-.08,.44,.27),(.14,.08,.16),'dd771b'), ((-.08,-.44,.27),(.14,.08,.16),'dd771b')],
    'tip': [((.40,.43,.27),(.34,.032,.055),'8f9c99'), ((.40,-.43,.27),(.34,.032,.055),'8f9c99'),
            ((.575,0,.23),(.045,.98,.26),'dd771b'), ((.603,0,.115),(.03,.98,.045),'8f9c99'),
            ((.545,.26,.23),(.03,.05,.24),'303c40'), ((.545,-.26,.23),(.03,.05,.24),'303c40'),
            ((.545,0,.345),(.05,.98,.03),'303c40')],
}


def _arm():
    return ''.join(_box('arm_'+k+str(i),(*p,0,0,0),size,c)
                   for k, parts in ARM.items() for i,(p,size,c) in enumerate(parts))


def _robot(name, x, y, z):
    air = name == 'uav'
    return f"""<model name="{name}"><static>false</static><pose>{_v((x,y,z,0,0,pi/2))}</pose>
    <link name="base"><gravity>false</gravity><kinematic>true</kinematic>
        <inertial><mass>2</mass><inertia><ixx>0.2</ixx><iyy>0.2</iyy><izz>0.2</izz></inertia></inertial>
        {_mesh(name)}
        {_camera(name)}{_depth() if air else _lidar(name)}
    </link>{'' if air else _slide(name)}</model>"""


def _slide(name):
    # 0.27 m horizontal, 0.05 m vertical. Joint position is along the inclined rail.
    return f"""<link name="blade"><gravity>false</gravity><kinematic>true</kinematic>
      <inertial><mass>0.3</mass><inertia><ixx>.03</ixx><iyy>.03</iyy><izz>.03</izz></inertia></inertial>
      {_mesh('blade')}</link>
    <joint name="blade_slide" type="prismatic">
      <parent>base</parent><child>blade</child>
      <axis><xyz>0.983282 0 -0.182089</xyz><limit><lower>0</lower><upper>{SLIDE}</upper></limit></axis>
    </joint>
    <plugin name="{name}_slide_control" filename="libgazebo_ros_joint_pose_trajectory.so">
      <ros><namespace>/{name}</namespace></ros><update_rate>50</update_rate></plugin>
    <plugin name="{name}_slide_feedback" filename="libgazebo_ros_joint_state_publisher.so">
      <ros><namespace>/{name}</namespace></ros><update_rate>30</update_rate>
      <joint_name>blade_slide</joint_name></plugin>"""


def _depth():
    return """<sensor name="altimetry" type="depth">
      <pose>0 0 -0.16 0 1.570796327 0</pose><always_on>true</always_on><update_rate>4</update_rate>
      <camera><horizontal_fov>1.38</horizontal_fov>
      <image><width>160</width><height>120</height><format>R8G8B8</format></image>
      <depth_camera/><clip><near>0.06</near><far>24</far></clip></camera>
      <plugin name="uav_altimetry" filename="libgazebo_ros_camera.so">
        <ros><namespace>/uav</namespace></ros><camera_name>height</camera_name>
        <frame_name>uav_camera_optical_frame</frame_name><min_depth>0.06</min_depth><max_depth>24</max_depth>
      </plugin></sensor>"""


SLIDE = (.27**2+.05**2)**.5
# Roof exercise markers use IDs outside the injectable range. No unseen XY goes to the UI.
FIRES = {45:(-17.5,16.9,6.5,1.35),46:(-7.4,16.9,6.,.95),47:(-21.5,9.6,4.4,1.05),
         48:(18.4,17.3,5.5,1.2),49:(4.9,12.,5.4,.8)}

def fire_height(tag):
    return (7.05,7.05,5.1,6.95,6.95)[tag-45]

def fires():
    for tag,(x,y,z,size) in FIRES.items():
        # Roof fiducial and emissive cone are visual only. No collision or pre-labelled map cells.
        h=fire_height(tag)
        sign=_sign(tag,True).replace('0 0 1.18 ',f'0 0 {h} ')
        yield f"""<model name="roof_{tag}"><static>true</static><pose>{x} {y} 0 0 0 0</pose>
        <link name="hotspot">{sign}
        <visual name="glow"><pose>0.85 0 {h-.1} 0 0 0</pose>
        <geometry><sphere><radius>{.28*size}</radius></sphere></geometry>
        <material><ambient>1 .24 .01 1</ambient><emissive>1 .23 .015 1</emissive></material>
        </visual></link></model>"""

def _environment():
    geom = [_box('ground',(0,0,-.08,0,0,0),(180,180,.16),'677074'),
            _box('floor',(0,0,-.08,0,0,0),(90,80,.16))]
    for name in ('apron','perimeter','office','warehouse','salvage','pipeyard','steelwork'):
        geom.append(_mesh(name))
    for j,(x,y,w,d,yaw,h,kind) in enumerate(_PLOTS):
        geom.append(_box(j,(x,y,h/2,0,0,yaw),(w,d,h)))
    return ''.join(geom)


def world():
    return f"""<?xml version="1.0"?><sdf version="1.6"><world name="park">
    <physics name="fleet" type="ode"><max_step_size>0.004</max_step_size>
        <real_time_update_rate>250</real_time_update_rate></physics>
    <scene><ambient>0.65 0.67 0.73 1</ambient><background>0.66 0.78 0.87 1</background>
        <shadows>false</shadows></scene>
    <light name="morning" type="directional"><cast_shadows>false</cast_shadows>
        <diffuse>0.78 0.73 0.65 1</diffuse><specular>0.01 0.01 0.01 1</specular>
        <direction>0.4 0.55 -0.8</direction></light>
    <gui><camera name="overview"><pose>8 -45 36.5 0 .711 1.761</pose></camera></gui>
    <plugin name="park_state" filename="libgazebo_ros_state.so">
        <ros><namespace>/gazebo</namespace></ros><update_rate>20</update_rate>
    </plugin>
    <model name="park_structures"><static>true</static><link name="site">
        {_environment()}
    </link></model>
    {''.join(fires())}
    {_robot('g1',-1.5,-16,0)}
    {_robot('g2', 1.5,-16,0)}
    {_robot('uav',0,-17,.5)}
    </world></sdf>"""
