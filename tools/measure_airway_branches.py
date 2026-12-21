#!/usr/bin/env python3
"""Measure branch-level airway lumen, wall, WA%, and Pi10.

This is a research prototype. Branches are labelled by topology
(B001, B002, ...), not by clinical anatomical names. Measurements are made
on planes orthogonal to a skeleton-derived centerline and should be reviewed
against an approved airway-analysis workstation before clinical use.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

import networkx as nx
import nibabel as nib
import numpy as np
from scipy import ndimage
from skimage.measure import find_contours
from skimage.morphology import skeletonize
from skan import Skeleton, summarize


def _load_case(
    case_dir: Path,
) -> tuple[np.ndarray, np.ndarray, tuple[float, float, float]]:
    lumen_image = nib.load(str(case_dir / "lung_airways.nii.gz"))
    wall_image = nib.load(str(case_dir / "lung_airways_wall.nii.gz"))
    lumen = np.asanyarray(lumen_image.dataobj) > 0
    wall = np.asanyarray(wall_image.dataobj) > 0
    spacing = tuple(float(value) for value in lumen_image.header.get_zooms()[:3])

    labels, count = ndimage.label(lumen)
    sizes = np.bincount(labels.ravel())
    if count == 0 or len(sizes) < 2:
        raise RuntimeError(f"No airway lumen in {case_dir}")
    main = labels == (1 + int(np.argmax(sizes[1:])))
    wall = wall & ndimage.binary_dilation(main, iterations=3)
    return main, wall, spacing


def _plane_basis(tangent: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    reference = (
        np.array([0.0, 0.0, 1.0])
        if abs(float(tangent[2])) < 0.9
        else np.array([1.0, 0.0, 0.0])
    )
    first = np.cross(tangent, reference)
    first /= np.linalg.norm(first) + 1e-12
    second = np.cross(tangent, first)
    second /= np.linalg.norm(second) + 1e-12
    return first, second


def _perimeter(mask: np.ndarray, step_mm: float) -> float:
    padded = np.pad(mask.astype(float), 1)
    contours = find_contours(padded, 0.5)
    if not contours:
        return math.nan
    contour = max(contours, key=len)
    return float(np.linalg.norm(np.diff(contour, axis=0), axis=1).sum() * step_mm)


def _measure_cross_section(
    lumen: np.ndarray,
    wall: np.ndarray,
    spacing: np.ndarray,
    distance: np.ndarray,
    point_xyz: np.ndarray,
    tangent_xyz: np.ndarray,
    step_mm: float = 0.25,
) -> dict[str, float]:
    point_index = np.rint(point_xyz).astype(int)
    point_index = np.clip(point_index, 0, np.asarray(lumen.shape) - 1)
    radius_mm = float(distance[tuple(point_index)])
    radius_mm = max(3.0, min(18.0, radius_mm * 2.8))
    axis = np.arange(-radius_mm, radius_mm + step_mm / 2, step_mm)
    first, second = _plane_basis(tangent_xyz)
    aa, bb = np.meshgrid(axis, axis, indexing="ij")
    offsets_mm = aa[..., None] * first + bb[..., None] * second
    sample_voxels = point_xyz[None, None, :] + offsets_mm / spacing
    coordinates = sample_voxels.reshape(-1, 3).T

    lumen_plane = (
        ndimage.map_coordinates(
            lumen.astype(np.uint8),
            coordinates,
            order=0,
            mode="constant",
            cval=0,
        ).reshape(aa.shape)
        > 0
    )
    wall_plane = (
        ndimage.map_coordinates(
            wall.astype(np.uint8),
            coordinates,
            order=0,
            mode="constant",
            cval=0,
        ).reshape(aa.shape)
        > 0
    )
    labels, count = ndimage.label(lumen_plane)
    if count == 0:
        return {"valid": False}
    center = (lumen_plane.shape[0] // 2, lumen_plane.shape[1] // 2)
    selected_label = labels[center]
    if selected_label == 0:
        center_component = labels[
            max(0, center[0] - 2):center[0] + 3,
            max(0, center[1] - 2):center[1] + 3,
        ]
        nonzero = center_component[center_component > 0]
        if len(nonzero) == 0:
            return {"valid": False}
        selected_label = int(np.bincount(nonzero).argmax())
    lumen_plane = labels == selected_label
    nearby = ndimage.binary_dilation(
        lumen_plane,
        iterations=max(1, int(math.ceil(2.0 / step_mm))),
    )
    wall_plane &= nearby

    lumen_area = float(lumen_plane.sum() * step_mm**2)
    wall_area = float(wall_plane.sum() * step_mm**2)
    perimeter = _perimeter(lumen_plane, step_mm)
    if lumen_area <= 0.2 or wall_area <= 0 or not math.isfinite(perimeter):
        return {"valid": False}
    equivalent_diameter = 2.0 * math.sqrt(lumen_area / math.pi)
    roundness = 4.0 * math.pi * lumen_area / max(perimeter**2, 1e-9)
    wa_pct = 100.0 * wall_area / (lumen_area + wall_area)
    valid = (
        1.0 <= equivalent_diameter <= 30.0
        and 2.0 <= perimeter <= 100.0
        and 0.08 <= roundness <= 1.2
        and 1.0 <= wa_pct <= 80.0
    )
    return {
        "valid": valid,
        "lumen_area_mm2": lumen_area,
        "wall_area_mm2": wall_area,
        "wa_pct": wa_pct,
        "perimeter_mm": perimeter,
        "equivalent_diameter_mm": equivalent_diameter,
        "roundness": roundness,
    }


def _branch_measurements(
    case_dir: Path,
    case_id: str,
    max_samples: int,
) -> tuple[list[dict], list[dict], dict]:
    lumen, wall, spacing_tuple = _load_case(case_dir)
    spacing = np.asarray(spacing_tuple, dtype=float)
    distance = ndimage.distance_transform_edt(lumen, sampling=spacing_tuple)
    skeleton_image = skeletonize(lumen)
    skeleton = Skeleton(skeleton_image, spacing=spacing_tuple)
    branch_table = summarize(skeleton, separator="_")
    affine = nib.load(str(case_dir / "lung_airways.nii.gz")).affine
    graph = nx.MultiGraph()
    for path_index, row in branch_table.iterrows():
        graph.add_edge(
            int(row.node_id_src),
            int(row.node_id_dst),
            path=int(path_index),
            length=float(row.branch_distance),
        )
    endpoints = [
        int(node)
        for node in np.flatnonzero(np.asarray(skeleton.degrees) == 1)
        if node in graph
    ]
    if not endpoints:
        raise RuntimeError(f"No skeleton endpoints in {case_id}")
    root = max(
        endpoints,
        key=lambda node: float(
            (affine @ np.array([*skeleton.coordinates[node], 1.0]))[2]
        ),
    )

    node_depth = nx.single_source_shortest_path_length(graph, root)
    parent_path_for_node: dict[int, int] = {}
    visited = {root}
    queue = [root]
    while queue:
        parent = queue.pop(0)
        for child in graph.neighbors(parent):
            if child in visited:
                continue
            edge_map = graph.get_edge_data(parent, child)
            path_index = min(edge_map.values(), key=lambda value: value["path"])["path"]
            parent_path_for_node[child] = path_index
            visited.add(child)
            queue.append(child)

    branch_id_for_path = {
        int(index): f"B{number:03d}"
        for number, (index, row) in enumerate(
            sorted(
                branch_table.iterrows(),
                key=lambda item: (
                    min(
                        node_depth.get(int(item[1].node_id_src), 10**6),
                        node_depth.get(int(item[1].node_id_dst), 10**6),
                    ),
                    -float(item[1].branch_distance),
                    int(item[0]),
                ),
            ),
            start=1,
        )
    }

    branch_rows: list[dict] = []
    section_rows: list[dict] = []
    label_image = np.zeros(lumen.shape, dtype=np.int16)
    root_world = affine @ np.array([*skeleton.coordinates[root], 1.0])
    anatomical_labels = {
        1: "trachea",
        2: "main_bronchus",
        3: "lobar_bronchus",
        4: "segmental_bronchus",
        5: "subsegmental_bronchus",
    }
    for path_index, row in branch_table.iterrows():
        path_index = int(path_index)
        path = skeleton.path_coordinates(path_index)
        if len(path) < 2:
            continue
        length_mm = float(skeleton.path_lengths()[path_index])
        source_id = int(row.node_id_src)
        target_id = int(row.node_id_dst)
        depth = min(
            node_depth.get(source_id, 10**6),
            node_depth.get(target_id, 10**6),
        )
        generation = depth + 1 if depth < 10**6 else None
        parent_node = source_id if node_depth.get(source_id) == depth else target_id
        child_node = target_id if parent_node == source_id else source_id
        parent_path = parent_path_for_node.get(parent_node)
        parent_branch_id = branch_id_for_path.get(parent_path) if parent_path is not None else ""
        branch_id = branch_id_for_path[path_index]
        mean_xyz = np.mean(path, axis=0)
        mean_world = affine @ np.array([*mean_xyz, 1.0])
        offset_x = float(mean_world[0] - root_world[0])
        if generation == 1:
            side = "midline"
        else:
            side = "right" if offset_x > 2.0 else "left" if offset_x < -2.0 else "midline"

        samples: list[dict] = []
        if length_mm >= 3.0 and len(path) >= 5:
            fractions = np.linspace(0.22, 0.78, min(max_samples, max(1, len(path) // 8)))
            for fraction in fractions:
                center_index = int(round(fraction * (len(path) - 1)))
                tangent_index = max(2, min(10, len(path) // 8))
                previous = path[max(0, center_index - tangent_index)].astype(float)
                following = path[min(len(path) - 1, center_index + tangent_index)].astype(float)
                tangent = (following - previous) * spacing
                norm = np.linalg.norm(tangent)
                if norm < 1e-6:
                    continue
                tangent /= norm
                measurement = _measure_cross_section(
                    lumen,
                    wall,
                    spacing,
                    distance,
                    path[center_index].astype(float),
                    tangent,
                )
                if measurement.get("valid"):
                    measurement["fraction"] = float(fraction)
                    samples.append(measurement)
                    section_rows.append(
                        {
                            "case_id": case_id,
                            "branch_id": branch_id,
                            "generation": generation,
                            "path_index": path_index,
                            "fraction": float(fraction),
                            **measurement,
                        }
                    )

        if samples:
            diameter_median = float(
                np.median([item["equivalent_diameter_mm"] for item in samples])
            )
            caliber_class = (
                "central_ge10mm"
                if diameter_median >= 10.0
                else "large_7to10mm"
                if diameter_median >= 7.0
                else "medium_4to7mm"
                if diameter_median >= 4.0
                else "small_2to4mm"
                if diameter_median >= 2.0
                else "sub2mm"
            )
            quality_tier = (
                "high"
                if length_mm >= 5.0
                and diameter_median >= 4.0
                and len(samples) >= 2
                and np.median([item["roundness"] for item in samples]) >= 0.25
                else "moderate"
                if length_mm >= 5.0 and diameter_median >= 2.0
                else "low"
            )
            branch_rows.append(
                {
                    "case_id": case_id,
                    "branch_id": branch_id,
                    "parent_branch_id": parent_branch_id,
                    "generation": generation,
                    "anatomical_level": anatomical_labels.get(generation, "distal_bronchus"),
                    "side": side,
                    "caliber_class": caliber_class,
                    "quality_tier": quality_tier,
                    "length_mm": round(length_mm, 3),
                    "n_valid_sections": len(samples),
                    "lumen_area_mm2_median": round(
                        float(np.median([item["lumen_area_mm2"] for item in samples])), 4
                    ),
                    "lumen_area_mm2_min": round(
                        float(np.min([item["lumen_area_mm2"] for item in samples])), 4
                    ),
                    "wall_area_mm2_median": round(
                        float(np.median([item["wall_area_mm2"] for item in samples])), 4
                    ),
                    "wa_pct_median": round(
                        float(np.median([item["wa_pct"] for item in samples])), 3
                    ),
                    "perimeter_mm_median": round(
                        float(np.median([item["perimeter_mm"] for item in samples])), 3
                    ),
                    "equivalent_diameter_mm_median": round(
                        diameter_median, 3
                    ),
                    "roundness_median": round(
                        float(np.median([item["roundness"] for item in samples])), 3
                    ),
                    "coordinate_x": round(float(np.mean(path[:, 0])), 3),
                    "coordinate_y": round(float(np.mean(path[:, 1])), 3),
                    "coordinate_z": round(float(np.mean(path[:, 2])), 3),
                }
            )
            branch_number = int(branch_id[1:])
            label_image[tuple(path.T)] = branch_number

    fit_rows_standard = [
        row
        for row in branch_rows
        if row["length_mm"] >= 5.0
        and 6.0 <= row["perimeter_mm_median"] <= 20.0
        and row["wa_pct_median"] <= 75.0
    ]
    fit_rows_all = [
        row
        for row in branch_rows
        if row["length_mm"] >= 5.0
        and row["perimeter_mm_median"] >= 3.0
        and row["wa_pct_median"] <= 75.0
    ]

    def fit_pi10(fit_rows: list[dict]) -> tuple[float, float, float, float]:
        if len(fit_rows) < 8:
            return math.nan, math.nan, math.nan, math.nan
        perimeters = np.asarray([row["perimeter_mm_median"] for row in fit_rows])
        wall_areas = np.asarray([row["wall_area_mm2_median"] for row in fit_rows])
        response = np.sqrt(np.maximum(wall_areas, 0))
        fit = np.polyfit(perimeters, response, 1)
        fit_slope, fit_intercept = float(fit[0]), float(fit[1])
        fit_pi10_value = fit_slope * 10.0 + fit_intercept
        predicted = fit_slope * perimeters + fit_intercept
        total = float(np.sum((response - response.mean()) ** 2))
        residual = float(np.sum((response - predicted) ** 2))
        fit_r2 = 1.0 - residual / total if total > 0 else math.nan
        return fit_pi10_value, fit_slope, fit_intercept, fit_r2

    pi10, slope, intercept, r_squared = fit_pi10(fit_rows_standard)
    pi10_all, _, _, r_squared_all = fit_pi10(fit_rows_all)

    summary = {
        "case_id": case_id,
        "main_tree_lumen_voxels": int(lumen.sum()),
        "skeleton_nodes": int(len(skeleton.coordinates)),
        "skeleton_paths": int(skeleton.n_paths),
        "valid_branches": len(branch_rows),
        "valid_cross_sections": len(section_rows),
        "fit_perimeter_range_mm": "6-20",
        "fit_branches": len(fit_rows_standard),
        "pi10_mm": round(pi10, 4) if math.isfinite(pi10) else "",
        "pi10_slope": round(slope, 6) if math.isfinite(slope) else "",
        "pi10_intercept": round(intercept, 6) if math.isfinite(intercept) else "",
        "pi10_r2": round(r_squared, 4) if math.isfinite(r_squared) else "",
        "pi10_status": (
            "estimated"
            if len(fit_rows_standard) >= 8 and math.isfinite(pi10)
            else "insufficient"
        ),
        "all_visible_fit_branches": len(fit_rows_all),
        "pi10_all_visible_mm": round(pi10_all, 4) if math.isfinite(pi10_all) else "",
        "pi10_all_visible_r2": (
            round(r_squared_all, 4) if math.isfinite(r_squared_all) else ""
        ),
        "max_generation": max(
            (int(row["generation"]) for row in branch_rows if row["generation"] is not None),
            default=0,
        ),
    }
    return branch_rows, section_rows, {"summary": summary, "label_image": label_image}


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mask_root", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--case", type=int, action="append")
    parser.add_argument("--max-samples", type=int, default=5)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    case_dirs = sorted(path for path in args.mask_root.iterdir() if path.is_dir())
    if args.case:
        case_dirs = [case_dirs[index - 1] for index in args.case]

    all_branches: list[dict] = []
    all_sections: list[dict] = []
    summaries: list[dict] = []
    for number, case_dir in enumerate(case_dirs, start=1):
        case_id = case_dir.name
        branches, sections, result = _branch_measurements(
            case_dir,
            case_id,
            args.max_samples,
        )
        all_branches.extend(branches)
        all_sections.extend(sections)
        summaries.append(result["summary"])
        label_image = nib.Nifti1Image(result["label_image"], nib.load(
            str(case_dir / "lung_airways.nii.gz")
        ).affine)
        nib.save(label_image, str(args.output_dir / f"{case_id}_branch_labels.nii.gz"))
        print(case_id, result["summary"])

    all_branches.sort(key=lambda row: (row["case_id"], int(row["branch_id"][1:])))
    all_sections.sort(
        key=lambda row: (row["case_id"], int(row["branch_id"][1:]), row["fraction"])
    )
    _write_csv(args.output_dir / "airway_branch_metrics.csv", all_branches)
    _write_csv(args.output_dir / "airway_cross_sections.csv", all_sections)
    _write_csv(args.output_dir / "airway_pi10_summary.csv", summaries)
    print(f"Wrote {len(all_branches)} branches and {len(all_sections)} sections")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
