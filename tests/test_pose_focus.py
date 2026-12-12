"""Crop geometry tests need neither a camera, a GUI nor model packages."""

import math
from types import SimpleNamespace as Point
import unittest

from rehab_records.knee import knee_angle
from rehab_records.pose_focus import pose_focus_roi, remap_crop_landmarks


def point(x=.5, y=.5, z=0, visibility=1, presence=1):
    return Point(x=x, y=y, z=z, visibility=visibility, presence=presence)


def pose():
    result = [point(visibility=0, presence=0) for _ in range(33)]
    for index, x, y in ((11,.60,.20), (23,.60,.50), (25,.42,.50), (27,.42,.85)):
        result[index] = point(x, y)
    return result


class PoseFocusTests(unittest.TestCase):
    def test_roi_keeps_visible_body_and_reserves_extension_space_both_sides(self):
        points = pose()
        width, height = 1600, 900
        x1, y1, x2, y2 = pose_focus_roi(points, width, height, 'left')
        calf = (.85-.50)*height
        self.assertLessEqual(x1, .42*width-calf)
        self.assertGreaterEqual(x2, .60*width+calf)
        self.assertLess(y1, .20*height)
        self.assertGreater(y2, .85*height)

    def test_roi_is_clamped_to_image_and_never_uses_invisible_outlier(self):
        points = pose()
        points[0] = point(-100, 200, visibility=.1)
        roi = pose_focus_roi(points, 160, 90, 'left')
        self.assertEqual(roi, (16, 6, 147, 88))
        points[0] = point(0, 0)
        self.assertEqual(pose_focus_roi(points, 160, 90, 'left')[:2], (0, 0))
        points[0] = point(1, 1)
        self.assertEqual(pose_focus_roi(points, 160, 90, 'left')[2:], (160, 90))

    def test_no_crop_when_selected_side_lost_or_geometry_degenerate(self):
        points = pose()
        self.assertIsNone(pose_focus_roi(points, 640, 480, 'right'))
        for field, value in (('visibility',.1), ('presence',.1), ('x',math.nan), ('y',1.1)):
            points = pose();setattr(points[25],field,value)
            self.assertIsNone(pose_focus_roi(points, 640, 480, 'left'))
        points=pose();points[27]=point(points[25].x,points[25].y)
        self.assertIsNone(pose_focus_roi(points, 640, 480, 'left'))
        self.assertIsNone(pose_focus_roi([],640,480,'left'))
        self.assertIsNone(pose_focus_roi(None,640,480,'left'))

    def test_crop_coordinates_restore_original_pixel_angle_across_aspect_ratios(self):
        for width,height,roi in ((1600,900,(200,80,1200,880)), (800,600,(100,50,700,550))):
            original=pose()
            original[27].x=.33
            original[23].z=-.1
            crop=[]
            x1,y1,x2,y2=roi
            for p in original:
                crop.append(point((p.x*width-x1)/(x2-x1), (p.y*height-y1)/(y2-y1),
                                  p.z*width/(x2-x1), p.visibility,p.presence))
            mapped=remap_crop_landmarks(crop,roi,width,height)
            self.assertAlmostEqual(knee_angle(mapped,width,height,'left',.65),
                                   knee_angle(original,width,height,'left',.65))
            self.assertAlmostEqual(mapped[23].x,original[23].x)
            self.assertAlmostEqual(mapped[23].z,original[23].z)
            self.assertEqual(mapped[23].visibility,original[23].visibility)
            self.assertIsNot(mapped[23],crop[23])

    def test_extrapolated_crop_points_cannot_become_valid_full_frame_points(self):
        points=[point(-.1,.5),point(1.1,.5),point(.5,-.1),point(.5,1.1),point(math.nan,.5)]
        mapped=remap_crop_landmarks(points,(200,200,400,400),1000,800)
        for p in mapped:
            self.assertEqual((p.visibility,p.presence),(0,0))
        self.assertTrue(0 < mapped[0].x < 1)
        self.assertTrue(math.isnan(mapped[-1].x))

    def test_boundary_points_confidence_and_z_mapping(self):
        points=[point(0,0,-.2,.8,.9),point(1,1,.2,.7,.8)]
        mapped=remap_crop_landmarks(points,(100,50,500,350),1000,500)
        self.assertEqual((mapped[0].x,mapped[0].y,mapped[1].x,mapped[1].y),(.1,.1,.5,.7))
        self.assertAlmostEqual(mapped[0].z,-.08)
        self.assertEqual((mapped[0].visibility,mapped[0].presence),(.8,.9))
        self.assertEqual(remap_crop_landmarks([], (0,0,1,1),2,2),[])
        self.assertEqual(remap_crop_landmarks(None, (0,0,1,1),2,2),[])

    def test_invalid_geometry_or_confidence_is_not_silently_accepted(self):
        for width,height in ((0,400),(640,-1),(True,480),(1.5,400)):
            with self.assertRaises(ValueError):pose_focus_roi(pose(),width,height,'left')
        for roi in (None,(0,0,0,1),(-1,0,3,3),(0,0,11,3),(0.,0,3,3)):
            with self.assertRaises(ValueError):remap_crop_landmarks([],roi,10,10)
        with self.assertRaises(ValueError):pose_focus_roi(pose(),640,480,'front')
        with self.assertRaises(ValueError):pose_focus_roi(pose(),640,480,'left',math.nan)
        for p in (point(visibility=None),point(presence=1.1),point(z=math.inf)):
            mapped=remap_crop_landmarks([p],(0,0,10,10),10,10)[0]
            self.assertEqual((mapped.visibility,mapped.presence),(0,0))


if __name__ == '__main__':
    unittest.main()
