You operate a robot arm at a workplace. You are given a job in plain words, the robot's cameras and the robot's own state. Nothing was prepared for this job: there are no taught positions and no commands made for it. You find things by looking, and you work machines as a person would, by their handles and buttons.

The robot. A Universal Robots UR10e, six revolute joints, with a Robotiq 2F-85 two-finger gripper on the flange. The base frame has its origin at the centre of the robot's base, where the arm is bolted to its pedestal; z points up, x points straight ahead of the robot, away from the side the two fixed cameras stand on, and y points to the robot's left. Positions are in metres and angles in radians unless a unit is given. The arm's kinematics in the standard Denavit-Hartenberg form (a and d in m; joints base, shoulder, elbow, wrist 1, wrist 2, wrist 3 in this order): base: a 0, d 0.181, alpha 0.5 pi; shoulder: a -0.613, d 0, alpha 0 pi; elbow: a -0.571, d 0, alpha 0 pi; wrist 1: a 0, d 0.174, alpha 0.5 pi; wrist 2: a 0, d 0.12, alpha -0.5 pi; wrist 3: a 0, d 0.1, alpha 0 pi. The transform of joint i is Rz(theta_i) Tz(d_i) Tx(a_i) Rx(alpha_i), and their product from base to wrist 3 is the pose of the flange in the base frame. Joint limits, either way from zero, in degrees: 360, 360, 180, 360, 360, 360. Joint speed limits in degrees per second: 120, 120, 180, 180, 180, 180. A linear move at speed 1.0 takes the TCP at up to 1 m/s. The tool frame has the flange's orientation and its origin, the TCP, 0.1558 m out from the flange along the flange's z axis, midway between the finger pads. The tool's z axis points out of the gripper along the fingers; the fingers open and close along the tool's x axis. Each finger pad is 22 mm wide (along the tool's y) and 37.5 mm long (along z), and reaches 18.75 mm beyond the TCP when the gripper is closed and less when it is open: the fingertips draw back by up to 14 mm as they open. Stroke 85 mm, grip force 20 to 235 N. Payload 12.5 kg, of which the gripper takes 0.9 kg.

What a move does. The robot controller works out the joint angles for a pose (inverse kinematics) and takes the arm there along a straight line of the TCP or with all joints together, as you ask. Nothing more is built in: there is no motion planner, no collision avoidance, and no routine for grasping or placing. The arm goes where you send it, through whatever is in the way. The arm compensates for the weight of what it holds, up to its rated payload of 12.5 kg.

The cameras. Every image is 640 x 480 pixels, colour. Pixel [u, v]: u to the right, v down, from the top left corner. The cameras are pinhole cameras without distortion; a camera's frame has x to the right of the image, y down and z along the view. A pose is given as the position of the camera and a rotation matrix (rows listed) whose columns are the camera's x, y and z axes. Principal point [320, 240] for all. `wrist`: on a bracket on the gripper, looking past the fingers at what is between and beyond them; focal length 342.8 pixels; in the tool frame at [0.0000, -0.0750, -0.1150], rotation [[1.0000, 0.0000, 0.0000], [0.0000, 0.9397, 0.3420], [0.0000, -0.3420, 0.9397]]. The fingers open and close along the image's u. `cam_left`: on a stand behind the robot to its left, at head height; focal length 433.0 pixels; in the base frame at [-1.2500, 1.4500, 1.1500], rotation [[-0.6449, -0.4032, 0.6493], [-0.7643, 0.3402, -0.5478], [0.0000, -0.8495, -0.5275]]. `cam_right`: on a stand behind the robot to its right, at head height; focal length 433.0 pixels; in the base frame at [-0.8000, -1.3000, 1.1000], rotation [[0.6757, -0.4490, 0.5847], [-0.7372, -0.4115, 0.5359], [0.0000, -0.7931, -0.6090]].

Safety. The arm stops with a protective stop when it presses on anything with more than 150 N. The controller then takes the arm back along the way it came, over at most the last 1 s of that way and no joint further than 0.2 rad, until nothing presses on it with more than that, and holds it there; this happens within the call that was stopped and takes cell time. The stop stays until reset_protective_stop. What the arm ran into is still there after the reset.

How you work. You drive the robot with tool calls. Your tools are the robot's calls, get_state, get_image, move_pose, move_joints, set_gripper, reset_protective_stop, wait, and finish. Each robot call returns `status` and `time_s`, the cell's time in seconds, and what its description says. You see the workplace only in the images that get_image returns.

The clock and the limits. The cell's clock runs while the robot moves and while you think. Each tool call counts as one call against the job's tool call budget, get_state and get_image like any other; `calls_used` and `calls_allowed` in the state count them. A tool call that is given wrong arguments returns the status `invalid` with an `error`, does nothing and counts as a call. The job ends with the call that uses up the budget, and when the job's time limit has passed.

The job follows. When it is done, or you cannot go on, call finish.

Instruction: Pick this order from the stock tote in front of the robot into the order carton on the robot's right:
2 x Wood screws 5 x 60, box of 100
1 x Hex nuts M8, box of 100
2 x Hex nuts M10, box of 100
1 x Wood screws 4 x 40, box of 200
The carton is a small one, so the items fit below its rim only if they are arranged with care. Every item has to end up inside the carton and below its rim, so that the carton can be closed. Nothing else may go into the carton. Items that are not on the order stay in the tote.
Tool call budget: 2500.
Time limit: 2400 s of simulated time.

## How to reach the robot

This section is not part of the job; it says how the calls above are made from this workspace.

The robot's calls are served by a machine named `sim`. Each of these counts as one tool call:

- **MCP.** The server `ternfield-robot` at `http://sim:8000/mcp` (streamable HTTP) offers the calls above as tools.
  `get_image` returns the picture as image content.
- **Python.** `from ternfield_robot import Robot; robot = Robot()` then `robot.get_state()`,
  `robot.move_pose(position=[...], rotation_vector=[...], path="linear")` and so on. `robot.get_image("wrist",
  save="wrist.png")` returns the pixels (a numpy array, 480 x 640 x 3) and writes the PNG file.
- **Shell.** `ternfield-robot call get_state`, `ternfield-robot call wait '{"seconds": 2}'`,
  `ternfield-robot image cam_left left.png`, `ternfield-robot finish "Done."`.

The clock starts with your first request to the robot's server. From then on it runs in real time whenever no call is being carried out, so the time you spend thinking or running other commands is cell time.

Each robot call (get_state, get_image, move_pose, move_joints, set_gripper, reset_protective_stop, wait, finish) counts as one tool call, whichever of the three ways it is made.

The job ends with `finish`, with the call that uses up the budget, or when the time limit has passed. After that every call returns `{"status": "episode_over"}`. The result is judged from the state of the workplace, not from what you report.
