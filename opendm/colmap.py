"""COLMAP GLOMAP integration and OpenSfM model conversion."""

import json
import math
import os
import shlex
import shutil


def _read_model(model_path):
    cameras = {}
    with open(os.path.join(model_path, "cameras.txt"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split()
            camera_id = int(fields[0])
            model_name = fields[1]
            width, height = int(fields[2]), int(fields[3])
            params = [float(value) for value in fields[4:]]
            cameras[camera_id] = _camera_to_opensfm(model_name, width, height, params)

    images = {}
    with open(os.path.join(model_path, "images.txt"), encoding="utf-8") as f:
        lines = iter(f)
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split(maxsplit=9)
            if len(fields) != 10:
                raise ValueError("Invalid COLMAP image record: %s" % line)

            image_id = int(fields[0])
            camera_id = int(fields[8])
            image_name = fields[9]
            points_line = next(lines, "").strip()
            points_fields = points_line.split() if points_line else []
            if len(points_fields) % 3:
                raise ValueError("Invalid COLMAP 2D point record for %s" % image_name)
            points2d = []
            for index in range(0, len(points_fields), 3):
                points2d.append((
                    float(points_fields[index]),
                    float(points_fields[index + 1]),
                    int(points_fields[index + 2]),
                ))
            images[image_id] = {
                "camera_id": camera_id,
                "name": image_name,
                "rotation": _quaternion_to_rotvec([float(value) for value in fields[1:5]]),
                "translation": [float(value) for value in fields[5:8]],
                "points2d": points2d,
            }

    points = {}
    with open(os.path.join(model_path, "points3D.txt"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split()
            if len(fields) < 8 or (len(fields) - 8) % 2:
                raise ValueError("Invalid COLMAP 3D point record: %s" % line)
            point_id = int(fields[0])
            points[point_id] = {
                "coordinates": [float(value) for value in fields[1:4]],
                "color": [int(value) for value in fields[4:7]],
                "track": [
                    (int(fields[index]), int(fields[index + 1]))
                    for index in range(8, len(fields), 2)
                ],
            }

    if not cameras or not images or not points:
        raise ValueError("COLMAP model is missing cameras, registered images, or 3D points")
    for image in images.values():
        if image["camera_id"] not in cameras:
            raise ValueError("COLMAP image references an unknown camera")
    return {"cameras": cameras, "images": images, "points": points}


def _camera_to_opensfm(model_name, width, height, params):
    if width <= 0 or height <= 0:
        raise ValueError("COLMAP camera dimensions must be positive")
    max_dim = float(max(width, height))
    model_parameters = {
        "SIMPLE_PINHOLE": (["f", "cx", "cy"], "brown"),
        "PINHOLE": (["fx", "fy", "cx", "cy"], "brown"),
        "SIMPLE_RADIAL": (["f", "cx", "cy", "k1"], "brown"),
        "RADIAL": (["f", "cx", "cy", "k1", "k2"], "brown"),
        "OPENCV": (["fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2"], "brown"),
        "SIMPLE_RADIAL_FISHEYE": (["f", "cx", "cy", "k1"], "fisheye"),
        "RADIAL_FISHEYE": (["f", "cx", "cy", "k1", "k2"], "fisheye"),
        "OPENCV_FISHEYE": (["fx", "fy", "cx", "cy", "k1", "k2", "k3", "k4"], "fisheye_opencv"),
    }
    if model_name not in model_parameters:
        raise ValueError(
            "COLMAP camera model %s is not supported by the ODM adapter" % model_name
        )

    names, projection_type = model_parameters[model_name]
    if len(params) != len(names):
        raise ValueError("Unexpected parameter count for COLMAP camera model %s" % model_name)
    values = dict(zip(names, params))
    focal_x = values.get("fx", values.get("f")) / max_dim
    focal_y = values.get("fy", values.get("f")) / max_dim
    camera = {
        "projection_type": projection_type,
        "width": width,
        "height": height,
        "focal_x": focal_x,
        "focal_y": focal_y,
        "c_x": (values.get("cx", width / 2.0) - width / 2.0) / max_dim,
        "c_y": (height / 2.0 - values.get("cy", height / 2.0)) / max_dim,
    }
    if projection_type == "brown":
        camera.update({
            "k1": values.get("k1", 0.0),
            "k2": values.get("k2", 0.0),
            "k3": 0.0,
            "p1": values.get("p1", 0.0),
            "p2": values.get("p2", 0.0),
        })
    else:
        camera.update({
            "k1": values.get("k1", 0.0),
            "k2": values.get("k2", 0.0),
            "k3": values.get("k3", 0.0),
            "k4": values.get("k4", 0.0),
        })
    return camera


def _quaternion_to_rotvec(quaternion):
    norm = math.sqrt(sum(value * value for value in quaternion))
    if norm == 0:
        raise ValueError("Invalid zero-length COLMAP rotation quaternion")
    w, x, y, z = [value / norm for value in quaternion]
    vector_norm = math.sqrt(x * x + y * y + z * z)
    if vector_norm < 1e-12:
        return [0.0, 0.0, 0.0]
    angle = 2.0 * math.atan2(vector_norm, w)
    scale = angle / vector_norm
    return [x * scale, y * scale, z * scale]


def _normalized_image_point(x, y, width, height):
    max_dim = float(max(width, height))
    return ((x - width / 2.0) / max_dim, (height / 2.0 - y) / max_dim)


def _write_opensfm_model(model, reconstruction_path, tracks_path):
    camera_ids = {}
    cameras = {}
    for camera_id, camera in model["cameras"].items():
        opensfm_id = "colmap_camera_%s" % camera_id
        camera_ids[camera_id] = opensfm_id
        cameras[opensfm_id] = camera

    image_names = {}
    seen_image_names = set()
    shots = {}
    for image_id, image in model["images"].items():
        image_name = os.path.basename(image["name"])
        if image_name in seen_image_names:
            raise ValueError("COLMAP model contains duplicate image basenames")
        seen_image_names.add(image_name)
        image_names[image_id] = image_name
        shots[image_name] = {
            "rotation": image["rotation"],
            "translation": image["translation"],
            "camera": camera_ids[image["camera_id"]],
        }

    points = {
        str(point_id): {
            "coordinates": point["coordinates"],
            "color": point["color"],
        }
        for point_id, point in model["points"].items()
    }

    observation_count = 0
    for point_id, point in model["points"].items():
        for image_id, point2d_index in point["track"]:
            image = model["images"].get(image_id)
            if image is None or point2d_index < 0 or point2d_index >= len(image["points2d"]):
                raise ValueError("COLMAP point track references a missing image observation")
            if image["points2d"][point2d_index][2] != point_id:
                raise ValueError("COLMAP point track does not match its image observation")
            observation_count += 1
    if observation_count == 0:
        raise ValueError("COLMAP model contains no tracked 3D observations")

    with open(reconstruction_path, "w", encoding="utf-8") as f:
        json.dump([{"cameras": cameras, "shots": shots, "points": points}], f)

    images_by_id = model["images"]
    with open(tracks_path, "w", encoding="utf-8") as f:
        f.write("OPENSFM_TRACKS_VERSION_v2\n")
        for point_id, point in model["points"].items():
            for image_id, point2d_index in point["track"]:
                image = images_by_id[image_id]
                x, y, _ = image["points2d"][point2d_index]
                camera = model["cameras"][image["camera_id"]]
                norm_x, norm_y = _normalized_image_point(
                    x, y, camera["width"], camera["height"]
                )
                color = point["color"]
                fields = (
                    image_names[image_id], point_id, point2d_index, norm_x, norm_y,
                    1.0 / max(camera["width"], camera["height"]),
                    color[0], color[1], color[2], -1, -1,
                )
                f.write("\t".join(str(value) for value in fields) + "\n")


def _run_colmap(args, command, *arguments):
    from opendm import system

    executable = args.colmap_path
    if not (os.path.isfile(executable) and os.access(executable, os.X_OK)):
        executable = shutil.which(executable)
    if not executable:
        raise system.ExitException(
            "COLMAP was selected with --sfm-backend colmap, but its executable "
            "was not found. Install COLMAP and set --colmap-path if needed."
        )
    command_line = " ".join(
        [shlex.quote(executable), shlex.quote(command)]
        + [shlex.quote(str(argument)) for argument in arguments]
    )
    system.run(command_line)


def _write_alignment_priors(path, photos, georef, image_names):
    from opendm import location, system
    from pyproj import CRS

    photo_by_name = {photo.filename: photo for photo in photos}
    crs_4326 = CRS.from_epsg(4326)
    count = 0
    with open(path, "w", encoding="utf-8") as f:
        for image_name in image_names:
            photo = photo_by_name.get(image_name)
            if photo is None or photo.latitude is None or photo.longitude is None:
                continue
            altitude = photo.altitude if photo.altitude is not None else 0.0
            x, y, z = location.transform3(
                crs_4326, georef.srs, photo.longitude, photo.latitude, altitude
            )
            f.write("%s %.9f %.9f %.9f\n" % (
                image_name,
                x - georef.utm_east_offset,
                y - georef.utm_north_offset,
                z,
            ))
            count += 1
    if count < 3:
        raise system.ExitException(
            "COLMAP georeferencing needs at least three registered images with GPS coordinates."
        )
    return count


def reconstruct(args, tree, reconstruction):
    from opendm import log, system

    if reconstruction.has_gcp():
        raise system.ExitException("The experimental COLMAP backend does not support GCPs yet.")
    if reconstruction.multi_camera:
        raise system.ExitException("The experimental COLMAP backend supports single-camera datasets only.")
    if args.rolling_shutter:
        raise system.ExitException("The experimental COLMAP backend does not support rolling-shutter correction.")
    if args.cameras or args.use_fixed_camera_params or args.use_hybrid_bundle_adjustment:
        raise system.ExitException(
            "The experimental COLMAP backend does not support camera overrides or OpenSfM bundle-adjustment options."
        )
    if args.split or args.split_image_groups or args.sm_cluster:
        raise system.ExitException("The experimental COLMAP backend does not support split/merge processing.")
    if any(photo.mask for photo in reconstruction.photos):
        raise system.ExitException("The experimental COLMAP backend does not support image masks yet.")
    if any(any(char.isspace() for char in photo.filename) for photo in reconstruction.photos):
        raise system.ExitException("The experimental COLMAP backend does not support spaces in image filenames.")
    if args.camera_lens not in ("auto", "perspective", "brown", "fisheye", "fisheye_opencv"):
        raise system.ExitException(
            "The experimental COLMAP backend supports perspective and fisheye camera models only."
        )

    work_dir = os.path.join(tree.opensfm, "colmap")
    if not os.path.isdir(work_dir):
        os.makedirs(work_dir)
    database_path = os.path.join(work_dir, "database.db")
    calibrated_database = os.path.join(work_dir, "database_global.db")
    sparse_path = os.path.join(work_dir, "sparse")
    if os.path.exists(database_path):
        os.remove(database_path)
    if os.path.exists(calibrated_database):
        os.remove(calibrated_database)
    if os.path.isdir(sparse_path):
        shutil.rmtree(sparse_path)
    os.makedirs(sparse_path)

    camera_model = "OPENCV_FISHEYE" if args.camera_lens in ("fisheye", "fisheye_opencv") else "OPENCV"
    _run_colmap(
        args, "feature_extractor",
        "--database_path", database_path,
        "--image_path", tree.dataset_raw,
        "--ImageReader.single_camera", "1",
        "--ImageReader.camera_model", camera_model,
    )

    if reconstruction.is_georeferenced():
        _run_colmap(args, "spatial_matcher", "--database_path", database_path)
    elif len(reconstruction.photos) <= 200:
        _run_colmap(args, "exhaustive_matcher", "--database_path", database_path)
    else:
        overlap = max(10, args.matcher_order)
        _run_colmap(
            args, "sequential_matcher",
            "--database_path", database_path,
            "--SequentialMatching.overlap", overlap,
        )
        log.ODM_WARNING(
            "COLMAP is using sequential matching without GPS; non-sequential image sets may be incomplete."
        )

    shutil.copyfile(database_path, calibrated_database)
    _run_colmap(args, "view_graph_calibrator", "--database_path", calibrated_database)
    _run_colmap(
        args, "global_mapper",
        "--database_path", calibrated_database,
        "--image_path", tree.dataset_raw,
        "--output_path", sparse_path,
    )

    model_dirs = []
    if os.path.isfile(os.path.join(sparse_path, "cameras.bin")):
        model_dirs.append(sparse_path)
    model_dirs.extend(sorted({
        root for root, _, files in os.walk(sparse_path)
        if "cameras.bin" in files
    } - set(model_dirs)))
    if not model_dirs:
        raise system.ExitException("COLMAP GLOMAP completed without producing a sparse model.")

    best_model = None
    best_text_path = None
    for index, model_dir in enumerate(model_dirs):
        text_path = os.path.join(work_dir, "text_model_%s" % index)
        if os.path.isdir(text_path):
            shutil.rmtree(text_path)
        _run_colmap(
            args, "model_converter",
            "--input_path", model_dir,
            "--output_path", text_path,
            "--output_type", "TXT",
        )
        try:
            parsed_model = _read_model(text_path)
        except (OSError, ValueError) as exc:
            raise system.ExitException("Cannot import COLMAP model: %s" % exc)
        if len(parsed_model["cameras"]) != 1:
            raise system.ExitException(
                "The experimental COLMAP backend produced multiple camera models; use OpenSfM for this dataset."
            )
        if best_model is None or len(parsed_model["images"]) > len(best_model["images"]):
            best_model = parsed_model
            best_text_path = text_path
            best_model_dir = model_dir

    if reconstruction.is_georeferenced():
        reference_images = os.path.join(work_dir, "reference_images.txt")
        _write_alignment_priors(
            reference_images,
            reconstruction.photos,
            reconstruction.georef,
            [os.path.basename(image["name"]) for image in best_model["images"].values()],
        )
        aligned_model_dir = os.path.join(work_dir, "aligned")
        if os.path.isdir(aligned_model_dir):
            shutil.rmtree(aligned_model_dir)
        _run_colmap(
            args, "model_aligner",
            "--input_path", best_model_dir,
            "--output_path", aligned_model_dir,
            "--ref_images_path", reference_images,
            "--ref_is_gps", "0",
            "--alignment_type", "custom",
            "--alignment_max_error", max(1.0, args.gps_accuracy or 10.0),
        )
        aligned_text_path = os.path.join(work_dir, "aligned_text")
        if os.path.isdir(aligned_text_path):
            shutil.rmtree(aligned_text_path)
        _run_colmap(
            args, "model_converter",
            "--input_path", aligned_model_dir,
            "--output_path", aligned_text_path,
            "--output_type", "TXT",
        )
        try:
            best_model = _read_model(aligned_text_path)
        except (OSError, ValueError) as exc:
            raise system.ExitException("Cannot import aligned COLMAP model: %s" % exc)
        best_text_path = aligned_text_path

    if len(best_model["images"]) < len(reconstruction.photos):
        log.ODM_WARNING(
            "COLMAP registered %s of %s input images; downstream products use registered images only."
            % (len(best_model["images"]), len(reconstruction.photos))
        )
    try:
        _write_opensfm_model(
            best_model,
            tree.opensfm_reconstruction,
            os.path.join(tree.opensfm, "tracks.csv"),
        )
    except ValueError as exc:
        raise system.ExitException("Cannot convert COLMAP model for ODM: %s" % exc)
    log.ODM_INFO(
        "Imported COLMAP reconstruction from %s into the OpenSfM-compatible ODM pipeline."
        % best_text_path
    )
