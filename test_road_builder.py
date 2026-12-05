"""Road connectivity, native drop events and camera-independent editing."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPainterPath, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog

from road_builder import RoadBuilder
from road_controls import SignDialog
from road_drawing import TILE, road_surface
from road_layout import RoadType, Section, Side, Sign, connects, decode_layout, encode_layout, starter_layout
from route_preview import Driver, TestDrive
from settings import STANDSTILL_GAP_M, TICK_MS, VehicleKind


class RouteTests(unittest.TestCase):
    def test_spawn_fills_only_clear_ordinary_lanes_in_both_driving_modes(self):
        roads = {(0, 0): Section(RoadType.STRAIGHT), (1, 0): Section(RoadType.CROSSROADS),
                 (2, 0): Section(RoadType.BEND, 2), (1, 1): Section(RoadType.ROUNDABOUT),
                 (-1, 0): Section(RoadType.T_JUNCTION)}
        for left_hand in (False, True):
            with self.subTest(left_hand=left_hand):
                drive = TestDrive(roads, (1, 0), count=0, left_hand=left_hand)
                occupied = []
                while (driver := drive.add_vehicle()) is not None:
                    leg = driver.legs[0]
                    self.assertIn(leg.cell, [(0, 0), (2, 0)])
                    body = driver.footprint()
                    self.assertFalse(any(body.intersects(other) for other in occupied))
                    local = QPainterPath()
                    local.addPolygon(body.translated(-leg.cell[0] * TILE, -leg.cell[1] * TILE))
                    self.assertTrue(road_surface(roads[leg.cell]).contains(local))
                    for bounds, transform in driver.placed_sections():
                        self.assertIs(drive.vehicle_at(transform.map(bounds.center())), driver)
                    occupied.append(body)
                    self.assertLess(len(occupied), 40)
                self.assertGreater(len({d.car.kind for d in drive.drivers}), 1)
                self.assertEqual(len(drive.drivers), len(occupied))
                last = drive.drivers[-1]
                drive.remove_vehicle(last)
                self.assertGreater(drive.add_vehicle().number, last.number)

    def test_moving_follower_needs_braking_room_across_a_tile_boundary(self):
        roads = {(0, 0): Section(RoadType.STRAIGHT), (1, 0): Section(RoadType.STRAIGHT)}
        drive = TestDrive(roads, (0, 0), count=0)
        follower = Driver(0, roads, (0, 0), Side.WEST, False, False, 7)
        candidate = Driver(1, roads, (1, 0), Side.WEST, False, False, 7)
        follower.car.front_m = follower.legs[0].end - 3
        follower.prepare()
        candidate.car.front_m = candidate.car.kind.length_m + 1
        follower.car.speed_mps = 10
        gap, _ = follower.leader([candidate], {candidate: candidate.pose()})
        self.assertGreater(gap, STANDSTILL_GAP_M)
        self.assertFalse(drive._followers_can_stop(candidate, [follower]))
        follower.car.speed_mps = 0
        self.assertTrue(drive._followers_can_stop(candidate, [follower]))

    def test_long_vehicle_overhang_stays_clear_of_oncoming_car_on_a_bend(self):
        roads = {(0, 0): Section(RoadType.BEND)}
        drive = TestDrive(roads, (0, 0), count=0)
        lorry = Driver(0, roads, (0, 0), Side.NORTH, False, False, 7, VehicleKind.ARTICULATED_LORRY)
        car = Driver(1, roads, (0, 0), Side.EAST, False, False, 7)
        drive.drivers.extend([lorry, car])
        lorry.car.front_m, car.car.front_m = 14.4, 21.5
        lorry.car.speed_mps = car.car.speed_mps = 6.0
        for _ in range(1000):
            drive.advance()
            self.assertFalse(lorry.footprint().intersects(car.footprint()))
            if drive.finished:
                break
        self.assertTrue(drive.finished)

    def test_connections_require_two_matching_openings(self):
        roads = {(-2, 0): Section(RoadType.STRAIGHT), (-1, 0): Section(RoadType.BEND)}
        self.assertFalse(connects(roads, (-2, 0), Side.EAST))
        roads[-1, 0] = Section(RoadType.BEND, 2)
        self.assertTrue(connects(roads, (-2, 0), Side.EAST))
        self.assertTrue(connects(roads, (-1, 0), Side.WEST))
        self.assertEqual(decode_layout(encode_layout(roads)), roads)

    def test_drive_uses_roundabout_then_stops_at_open_end(self):
        roads = {(0, 0): Section(RoadType.STRAIGHT), (1, 0): Section(RoadType.ROUNDABOUT),
                 (2, 0): Section(RoadType.STRAIGHT)}
        drive = TestDrive(roads, (0, 0), count=1)
        driver, = drive.drivers
        saw_ring = False
        for _ in range(2000):
            drive.advance()
            if driver.legs[0].cell == (1, 0):
                saw_ring = True
                point, _ = driver.pose()
                self.assertGreater((point - QPointF(TILE / 2, TILE / 2)).manhattanLength(), TILE / 5)
            if drive.finished:
                break
        self.assertTrue(saw_ring)
        self.assertTrue(drive.finished)
        self.assertEqual(driver.car.speed_mps, 0)
        self.assertEqual(driver.legs[0].cell, (2, 0))
        self.assertAlmostEqual(driver.pose()[0].x(), TILE)

    def test_starter_circuit_repeats(self):
        start = (-2, -1)
        drive = TestDrive(starter_layout(), start, random_turns=False, count=1)
        driver, = drive.drivers
        for _ in range(4000):
            previous = driver.legs[0].cell
            drive.advance()
            if previous != start and driver.legs[0].cell == start:
                break
        else:
            self.fail("The car did not complete its original straight-ahead circuit")
        self.assertGreater(driver.car.speed_mps, 0)



class RoadEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["TrafficLab tests", "-platform", "offscreen"])

    def setUp(self):
        self.editor = RoadBuilder()
        self.editor.resize(900, 520)
        self.editor.show()
        self.canvas = self.editor.canvas
        self.editor.new_layout()
        self.app.processEvents()
        self.addCleanup(self.editor.close)

    def point(self, x, y):
        return (self.canvas.origin() + QPointF((x + 0.5) * TILE, (y + 0.5) * TILE) * self.canvas.zoom).toPoint()

    def drag(self, start, end, button=Qt.MouseButton.LeftButton):
        QTest.mousePress(self.canvas, button, pos=start)
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(self.canvas, button, pos=end)

    def drop(self, kind, pos):
        model = self.editor.palette.model()
        index = model.index(list(RoadType).index(kind), 0)
        data = model.mimeData([index])
        args = (Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        try:
            enter = QDragEnterEvent(QPointF(pos), *args)
        except TypeError:  # Older Qt 6 versions take an integer position.
            enter = QDragEnterEvent(pos, *args)
        self.app.sendEvent(self.canvas, enter)
        self.assertTrue(enter.isAccepted())
        event = QDropEvent(QPointF(pos), *args)
        self.app.sendEvent(self.canvas, event)
        return event.isAccepted()

    def test_drop_move_rotate_and_delete_after_panning(self):
        centre = self.point(0, 0)
        self.drag(centre, centre + QPoint(TILE + 13, TILE // 2))
        self.assertFalse(self.canvas.roads)
        self.assertNotEqual(self.canvas.cell_at(centre), (0, 0))
        dest = self.point(-2, -1)
        self.assertTrue(self.drop(RoadType.BEND, dest))
        self.assertFalse(self.drop(RoadType.STRAIGHT, dest))
        self.assertEqual(self.canvas.roads, {(-2, -1): Section(RoadType.BEND)})
        QTest.keyClick(self.canvas, Qt.Key.Key_R)
        self.assertEqual(self.canvas.roads[-2, -1].turns, 1)
        self.drag(dest, self.point(-1, -1))
        self.assertEqual(self.canvas.roads, {(-1, -1): Section(RoadType.BEND, 1)})
        QTest.keyClick(self.canvas, Qt.Key.Key_Delete)
        self.assertEqual(self.canvas.roads, {})

    def test_inspect_moving_vehicle_after_pan_and_zoom_then_remove_it(self):
        roads = {(x, 0): Section(RoadType.STRAIGHT) for x in range(-1, 2)}
        self.canvas.replace_layout(roads.copy())
        self.editor.add_vehicle.click()
        drive, first = self.canvas.drive, self.canvas.selected_driver
        self.assertTrue(self.canvas.timer.isActive())
        self.assertTrue(self.editor.preview.isChecked())
        self.assertIn("Speed 0.0 km/h", self.editor.inspector.text())
        self.canvas._tick()
        self.editor.add_vehicle.click()
        other = self.canvas.selected_driver
        self.assertIs(self.canvas.drive, drive)
        self.assertIsNot(first, other)
        self.assertEqual(drive.elapsed_ms, TICK_MS)
        self.editor.zoom_in.trigger()
        point = self.point(0, 0)
        self.drag(point, point + QPoint(24, 35), Qt.MouseButton.MiddleButton)
        centre = first.footprint().boundingRect().center()
        pos = (self.canvas.origin() + centre * self.canvas.zoom).toPoint()
        QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton, pos=pos)
        self.assertIs(self.canvas.selected_driver, first)
        name = first.car.kind.name.replace("_", " ").capitalize()
        self.assertIn(f"{name} #{first.number + 1}", self.editor.inspector.text())
        speed = first.car.speed_mps
        self.canvas._tick()
        acceleration = (first.car.speed_mps - speed) / (TICK_MS / 1000)
        self.assertIn(f"Speed {first.car.speed_mps * 3.6:.1f} km/h", self.editor.inspector.text())
        self.assertGreater(acceleration, 0)
        self.assertIn(f"Acceleration {acceleration:+.2f} m/s²", self.editor.inspector.text())
        self.editor.remove_vehicle.click()
        self.assertEqual(drive.drivers, [other])
        self.assertIsNone(self.canvas.selected_driver)
        self.assertFalse(self.editor.remove_vehicle.isEnabled())
        self.canvas.select_vehicle(other)
        QTest.keyClick(self.canvas, Qt.Key.Key_Delete)
        self.assertEqual(drive.drivers, [])
        self.assertFalse(self.canvas.timer.isActive())
        self.editor.add_vehicle.click()
        self.assertTrue(self.canvas.timer.isActive())
        self.assertEqual(self.canvas.roads, roads)
        self.assertFalse(self.editor.dirty)

    def test_no_spawn_space_preserves_the_drive_and_shows_feedback(self):
        self.assertFalse(self.editor.add_vehicle.isEnabled())
        self.canvas.replace_layout({(0, 0): Section(RoadType.ROUNDABOUT)})
        self.editor.add_vehicle.click()
        self.assertIsNone(self.canvas.drive)
        self.assertIn("No clear", self.editor.status.text())
        self.editor.preview.trigger()
        drive = self.canvas.drive
        existing = drive.drivers.copy()
        self.canvas.select_vehicle(existing[0])
        self.editor.add_vehicle.click()
        self.assertIs(self.canvas.drive, drive)
        self.assertEqual(existing, drive.drivers)
        self.assertIs(self.canvas.selected_driver, existing[0])

    def test_inspector_shows_braking_and_resets_at_end_of_drive(self):
        self.canvas.replace_layout({(0, 0): Section(RoadType.STRAIGHT)})
        self.editor.add_vehicle.click()
        driver = self.canvas.selected_driver
        braked = False
        for _ in range(1000):
            self.canvas._tick()
            if driver.current_acceleration_mps2 < -0.01 and not driver.finished:
                self.assertIn(f"{driver.current_acceleration_mps2:+.2f} m/s²", self.editor.inspector.text())
                braked = True
            if driver.finished:
                break
        self.assertTrue(braked)
        self.assertTrue(driver.finished)
        self.assertIn("Speed 0.0 km/h", self.editor.inspector.text())
        self.editor.preview.trigger()
        self.assertIsNone(self.canvas.selected_driver)
        self.assertFalse(self.editor.remove_vehicle.isEnabled())

    def test_middle_drag_pans_over_road_and_occupied_move_is_rejected(self):
        self.drop(RoadType.CROSSROADS, self.point(0, 0))
        self.drop(RoadType.ROUNDABOUT, self.point(1, 0))
        before = self.canvas.roads.copy()
        delta = QPoint(31, -54)
        old = self.point(0, 0)
        self.drag(old, old + delta, Qt.MouseButton.MiddleButton)
        self.assertEqual(self.point(0, 0), old + delta)
        self.drag(self.point(0, 0), self.point(1, 0))
        self.assertEqual(self.canvas.roads, before)

    def test_palette_and_placed_section_can_be_released(self):
        palette = self.editor.palette
        pos = palette.visualItemRect(palette.item(0)).center()
        click = Qt.MouseButton.LeftButton
        QTest.mouseClick(palette.viewport(), click, pos=pos)
        QTest.mouseClick(palette.viewport(), click, pos=pos)
        self.assertIsNone(self.canvas.brush)
        QTest.mouseClick(palette.viewport(), click, pos=pos)
        QTest.mouseClick(self.canvas, click, pos=self.point(0, 0))
        self.assertIsNone(self.canvas.brush)
        self.assertFalse(palette.selectedItems())
        QTest.mouseClick(self.canvas, click, pos=self.point(0, 0))
        self.assertIsNone(self.canvas.selected)
        QTest.mouseClick(self.canvas, click, pos=self.point(1, 0))
        self.assertEqual(len(self.canvas.roads), 1)

    def test_wheel_zoom_stays_anchored_and_edits_use_scaled_coordinates(self):
        canvas = self.canvas
        anchor = QPointF(133, 87)
        world = (anchor - canvas.origin()) / canvas.zoom
        for modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier):
            event = QWheelEvent(anchor, canvas.mapToGlobal(anchor.toPoint()), QPoint(), QPoint(0, 120),
                                Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.ScrollUpdate, False)
            self.app.sendEvent(canvas, event)
            expected = 1.0 if modifiers == Qt.KeyboardModifier.NoModifier else 1.25
            self.assertAlmostEqual(canvas.zoom, expected)
        self.assertLess(((anchor - canvas.origin()) / canvas.zoom - world).manhattanLength(), 1e-8)
        self.editor.zoom_out.trigger()
        self.editor.zoom_in.trigger()
        self.assertAlmostEqual(canvas.zoom, 1.25)
        before = self.point(-1, 0)
        self.drag(before, before + QPoint(34, 57))
        self.assertEqual(self.point(-1, 0), before + QPoint(34, 57))
        self.assertTrue(self.drop(RoadType.BEND, self.point(-1, 0)))
        self.drag(self.point(-1, 0), self.point(0, 0))
        self.assertEqual(canvas.roads, {(0, 0): Section(RoadType.BEND)})
        for _ in range(20):
            self.editor.zoom_in.trigger()
        self.assertFalse(self.editor.zoom_in.isEnabled())

    def test_junction_controls_validate_rotate_and_round_trip(self):
        self.drop(RoadType.CROSSROADS, self.point(0, 0))
        self.editor.lights.trigger()
        dialog = SignDialog(self.canvas.roads[0, 0])
        ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
        for side in (Side.NORTH, Side.EAST):
            box = dialog.boxes[side]
            box.setCurrentIndex(box.findData(Sign.PRIORITY))
        self.assertFalse(ok.isEnabled())
        self.assertIn("Crossing", dialog.feedback.text())
        for side, sign in ((Side.EAST, Sign.GIVE_WAY), (Side.WEST, Sign.STOP)):
            box = dialog.boxes[side]
            box.setCurrentIndex(box.findData(sign))
        self.assertTrue(ok.isEnabled())
        self.canvas.set_controls(signs=dialog.draft.signs)
        self.editor.rotate.trigger()
        section = self.canvas.roads[0, 0]
        self.assertTrue(section.lights)
        self.assertIs(section.signs[Side.EAST], Sign.PRIORITY)
        self.assertEqual(decode_layout(encode_layout(self.canvas.roads)), self.canvas.roads)
        dialog.close()

    def test_click_to_place_and_reopen_saved_layout(self):
        palette = self.editor.palette
        item = palette.item(list(RoadType).index(RoadType.T_JUNCTION))
        QTest.mouseClick(palette.viewport(), Qt.MouseButton.LeftButton, pos=palette.visualItemRect(item).center())
        QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton, pos=self.point(-1, 1))
        self.editor.rotate.trigger()
        expected = {(-1, 1): Section(RoadType.T_JUNCTION, 1)}
        self.assertEqual(self.canvas.roads, expected)
        with TemporaryDirectory() as folder:
            filename = str(Path(folder) / "junction.json")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(filename, "")):
                self.assertTrue(self.editor.save_layout())
            self.editor.new_layout()
            with patch.object(QFileDialog, "getOpenFileName", return_value=(filename, "")):
                self.editor.open_layout()
            self.assertEqual(self.canvas.roads, expected)
            self.assertFalse(self.editor.dirty)
            self.editor.preview.trigger()
            self.assertIsNotNone(self.canvas.drive)
            self.assertTrue(self.canvas.timer.isActive())


if __name__ == "__main__":
    unittest.main()
