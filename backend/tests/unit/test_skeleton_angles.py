"""UT-ANG-01: joint-angle maths."""

import numpy as np

from dancecoach import synthetic
from dancecoach.preprocess import preprocess
from dancecoach.skeleton import JOINTS, angle_3pt, joint_angles, spine_lean


def test_exact_known_angles():
    b = np.array([0.0, 0.0])
    assert np.isclose(angle_3pt([1, 0], b, [1, 0]), 0.0)
    assert np.isclose(angle_3pt([1, 0], b, [0, 1]), 90.0)
    assert np.isclose(angle_3pt([1, 0], b, [-1, 0]), 180.0)
    assert np.isclose(angle_3pt([1, 0], b, [1, 1]), 45.0)


def test_vectorised_and_3d():
    a = np.array([[1, 0, 0], [0, 0, 1]], float)
    c = np.array([[0, 1, 0], [0, 0, -1]], float)
    out = angle_3pt(a, np.zeros((2, 3)), c)
    assert np.allclose(out, [90.0, 180.0])


def test_zero_length_segment_is_nan_not_error():
    with np.errstate(all="raise"):
        assert np.isnan(angle_3pt([0, 0], [0, 0], [1, 0]))


def test_spine_lean_signed():
    assert np.isclose(spine_lean(np.array([0.0, -1.0]), np.zeros(2)), 0.0)
    assert np.isclose(spine_lean(np.array([1.0, -1.0]), np.zeros(2)), 45.0)
    assert np.isclose(spine_lean(np.array([-1.0, -1.0]), np.zeros(2)), -45.0)


def test_joint_angles_shape_and_straight_arm():
    seq = synthetic.generate(lambda t: {"l_el": 0.0, "r_el": 90.0}, 1.0, 30)
    n = preprocess(seq)
    a = joint_angles(n.xyz, n.valid)
    assert a.shape == (n.frame_count, len(JOINTS))
    assert np.allclose(a[:, JOINTS.index("left_elbow")], 180.0, atol=0.5)
    assert np.allclose(a[:, JOINTS.index("right_elbow")], 90.0, atol=0.5)


def test_invalid_landmark_gives_nan():
    xy = np.random.default_rng(0).random((5, 33, 2))
    valid = np.ones((5, 33), bool)
    valid[2, 13] = False  # left elbow
    a = joint_angles(xy, valid)
    assert np.isnan(a[2, JOINTS.index("left_elbow")])
    assert not np.isnan(a[1, JOINTS.index("left_elbow")])
