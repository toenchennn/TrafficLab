# TrafficLab

Build a road layout by dragging sections onto a grid, test-drive a route, or
open the mixed-fleet traffic-light demo.

## Run the simulator

With Python 3 and PySide6 installed, run this command from the project directory.

```bash
python3 main.py
```

For a fresh setup on Linux, create a virtual environment and install the dependency first.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

## Road builder

The app opens on an editable example. Choose **New** for an empty grid. Drag
a straight, bend, T-junction, crossroads or roundabout from **Road sections**
onto an empty cell. You can also click a palette item and then click the grid.
Each placement releases the tool. A second click on the same palette item or
placed section clears the selection.

| Action | Control |
| --- | --- |
| Pan the world | Drag empty ground with the left button, or middle-drag anywhere |
| Zoom around the pointer | Hold **Ctrl** and scroll |
| Zoom around the centre of the view | Choose **Zoom in** or **Zoom out** |
| Move a section | Left-drag it to an empty cell |
| Rotate a section | Select it and press **R** for a clockwise quarter-turn |
| Remove a section | Select it and press **Delete** |
| Cancel placement or a move | Right-click or press **Esc** |
| Return to the layout or selected section | Choose **Centre view** |
| Keep or reopen a layout | Use **Save** or **Open** for a local JSON file |

### Traffic lights and priority signs

Select a tile and click **Traffic lights** to install or remove its signal heads.
On a junction the north–south and east–west approaches take turns, with an
all-red clearance interval. Lights on a roundabout meter its entrances.

Select a crossroads, T-junction or roundabout and choose **Priority signs**.
Each row names the direction a driver arrives **from**. Give way (205), Stop
(206) and Priority at this junction (301) apply to the selected approach.
The editor checks the whole junction as you edit. For example, if you assign
north–south priority, sign the crossing approaches with Give way or Stop.
A message identifies conflicting or incomplete settings and **OK** becomes
available when the combination is consistent. Lights and signs rotate and move
with their tile and are saved in the layout. Older layouts open unsigned.

### Test drive

Choose the driving side and routing mode below the palette, select a starting
section and click **Test drive**. Up to four cars start around the chosen road
and its nearest junctions. **Random connected exit** makes a fresh choice on
each approach, with a repeatable random seed. **Prefer straight ahead** takes a
connected straight exit first, followed by a near-side turn and then a far-side
turn. Cars follow their lane, queue behind slower traffic and brake at open
ends. Changing the driving side or routing mode restarts an active drive.
Editing the layout ends it.

Click **Add vehicle** to start a test drive with one vehicle or add one to
traffic already running. A random vehicle type starts from rest on a straight
or bend with room for its whole body and enough braking distance for traffic
behind it. If there is no clear position, the editor tells you.

Click any vehicle to see its type, ID, length, live speed in km/h and
acceleration in m/s². Negative acceleration shows braking. Choose
**Remove vehicle** or press **Delete** to remove the selected vehicle.
Vehicles belong to the current test drive. Saved layouts contain the roads,
lights and signs.

- **Unsigned crossroads and T-junctions.** A driver yields to conflicting traffic
  approaching from the right. TrafficLab uses that convention for both driving
  sides, including its left-hand simulation mode. The German rule for ordinary
  unsigned junctions is in [StVO § 8](https://www.gesetze-im-internet.de/stvo_2013/__8.html).
- **Signs and lights.** Stop requires a standstill, even on an empty road. Give
  way allows a driver to continue when clear. Active lights take precedence
  over the signs. On an unprotected green, a driver turning across oncoming
  traffic still yields. [StVO § 37](https://www.gesetze-im-internet.de/stvo_2013/__37.html),
  [§ 9](https://www.gesetze-im-internet.de/stvo_2013/__9.html),
  [Anlage 2](https://www.gesetze-im-internet.de/stvo_2013/anlage_2.html) and
  [Anlage 3](https://www.gesetze-im-internet.de/stvo_2013/anlage_3.html).
- **Roundabouts.** Choose **Give way at all entries (205 + 215)** to give
  circulating traffic priority. An unsigned circular junction applies priority
  from the right at each merge. With anticlockwise circulation the entering
  car comes from the right. With clockwise circulation the circulating car
  comes from the entrant’s right. [StVO § 8(1a)](https://www.gesetze-im-internet.de/stvo_2013/__8.html).

Vehicles can pass together on separate paths. A car already crossing clears
the conflict point with its rear bumper before another car takes it. When every
approach would yield to another, the simulator releases the earliest waiting
driver, breaking exact ties by vehicle number.

On bends, articulated buses pivot at their bellows and semi-trailers pivot
behind the tractor cab. The junction checks include the space each section
sweeps through a turn. At a compact roundabout, a vehicle too long to wait
between successive entrances waits for the ring to clear. Other vehicles can
enter again once its rear has left the roundabout.

## Signal demo

The signal demo runs nine vehicles on a single-lane loop. Watch a
motorcycle, two cars, a van, a standard bus, an articulated bus, a rigid box
lorry, a tractor with a semi-trailer and a tipper share one traffic light.
The window shows a 76-metre stretch of the loop. Vehicles come round again in
the same order.

The four-phase signal shows red for 8 seconds, red and amber together for
1 second, green for 4 seconds and amber for 3 seconds. On amber each driver
decides whether there is enough room to stop comfortably. A driver who is too
close to stop can continue through as long as the queue ahead allows it.

Use the selector above the road to switch driving sides. Traffic travels towards
the right in both modes, using the lower lane for right-hand traffic and the
upper lane for left-hand traffic. The vehicles and signal keep their progress
when you switch.

## How the vehicles move

Each vehicle draws a pull-away acceleration from its type's range when the
simulation starts and keeps it across laps. The fixed random seed makes runs
repeatable. For example, motorcycles draw from 2.8–4.0 m/s² and articulated
lorries from 0.7–1.1 m/s². Acceleration tapers as a vehicle approaches its
urban cruising speed.

Each driver follows the rear bumper ahead, including across the join in the
loop. The desired gap increases with speed and with the rate at which the
driver is catching up. At a standstill, drivers leave about two metres. Each
20-millisecond step uses the same starting positions for every driver. Vehicle
lengths, speeds and accelerations use metres and seconds throughout the model.

The urban profiles are simulation settings. Their dimensions and acceleration
ranges use the SUMO vehicle classes as a reference. Following uses the
Intelligent Driver Model, with a separate stopping-distance check for the
signal and the queue. [SUMO vehicle type defaults](https://sumo.dlr.de/docs/Vehicle_Type_Parameter_Defaults.html)
and [Intelligent Driver Model](https://traffic-simulation.de/info/info_IDM.html).

## Configure the simulator

Edit `settings.py` and restart the simulator to apply changes. `TICK_MS` sets
the time per simulation step. The four phase durations and
`JUNCTION_CLEARANCE_MS` are in milliseconds. `SECTION_LENGTH_M` sets the
physical size of a grid cell and `BUILDER_CARS` sets the maximum number of
cars placed automatically when you choose **Test drive**.

- In `settings.py`, swap the motorcycle and the standard bus in
  `DEFAULT_FLEET`. Watch how putting the bus ahead of the motorcycle changes
  the first queue to move off on green.
- In `VehicleKind`, change a vehicle type's pull-away range or comfortable
  braking rate to see how quickly it leaves a queue or approaches the light.
- Increase `GREEN_MS` to see how
  many more vehicles clear the line each cycle.

The window lives in `main.py`. The top-down drawings in `vehicle_drawing.py`
use ten pixels per metre and share their dimensions with the motion model.
Run `python3 -m unittest -v` to check map editing, route connectivity, vehicle
behaviour and signal timing.
