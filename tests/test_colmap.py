import json
import os
import tempfile
import unittest

from opendm import colmap


class TestColmapAdapter(unittest.TestCase):
    def test_reads_colmap_text_model_and_exports_opensfm_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = os.path.join(temp_dir, "model")
            os.makedirs(model_dir)
            with open(os.path.join(model_dir, "cameras.txt"), "w") as f:
                f.write("# cameras\n1 OPENCV 100 80 50 50 50 40 0.1 0.2 0.01 0.02\n")
            with open(os.path.join(model_dir, "images.txt"), "w") as f:
                f.write(
                    "# images\n"
                    "1 1 0 0 0 0 0 0 1 first.jpg\n"
                    "10 20 10 50 40 -1\n"
                    "2 1 0 0 0 -1 0 0 1 second.jpg\n"
                    "30 20 10\n"
                )
            with open(os.path.join(model_dir, "points3D.txt"), "w") as f:
                f.write("# points\n10 0 0 5 100 120 140 0.2 1 0 2 0\n")

            model = colmap._read_model(model_dir)
            reconstruction_path = os.path.join(temp_dir, "reconstruction.json")
            tracks_path = os.path.join(temp_dir, "tracks.csv")
            colmap._write_opensfm_model(model, reconstruction_path, tracks_path)

            with open(reconstruction_path) as f:
                reconstruction = json.load(f)[0]
            camera = reconstruction["cameras"]["colmap_camera_1"]
            self.assertEqual(camera["projection_type"], "brown")
            self.assertEqual(camera["focal_x"], 0.5)
            self.assertEqual(camera["c_x"], 0.0)
            self.assertEqual(reconstruction["shots"]["first.jpg"]["rotation"], [0.0, 0.0, 0.0])
            self.assertEqual(reconstruction["points"]["10"]["coordinates"], [0.0, 0.0, 5.0])

            with open(tracks_path) as f:
                tracks = f.read().splitlines()
            self.assertEqual(tracks[0], "OPENSFM_TRACKS_VERSION_v2")
            self.assertEqual(len(tracks), 3)
            first_observation = tracks[1].split("\t")
            self.assertEqual(first_observation[:3], ["first.jpg", "10", "0"])
            self.assertAlmostEqual(float(first_observation[3]), -0.4)
            self.assertAlmostEqual(float(first_observation[4]), 0.2)

    def test_rejects_unsupported_camera_models(self):
        with self.assertRaisesRegex(ValueError, "not supported"):
            colmap._camera_to_opensfm("FULL_OPENCV", 100, 80, [1.0] * 12)

    def test_validates_tracks_before_writing_reconstruction(self):
        model = {
            "cameras": {1: colmap._camera_to_opensfm("SIMPLE_PINHOLE", 100, 80, [50, 50, 40])},
            "images": {
                1: {
                    "camera_id": 1,
                    "name": "photo.jpg",
                    "rotation": [0.0, 0.0, 0.0],
                    "translation": [0.0, 0.0, 0.0],
                    "points2d": [(10.0, 20.0, 10)],
                }
            },
            "points": {
                10: {
                    "coordinates": [0.0, 0.0, 5.0],
                    "color": [100, 120, 140],
                    "track": [(99, 0)],
                }
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            reconstruction_path = os.path.join(temp_dir, "reconstruction.json")
            tracks_path = os.path.join(temp_dir, "tracks.csv")
            with self.assertRaisesRegex(ValueError, "missing image observation"):
                colmap._write_opensfm_model(model, reconstruction_path, tracks_path)
            self.assertFalse(os.path.exists(reconstruction_path))


if __name__ == "__main__":
    unittest.main()
