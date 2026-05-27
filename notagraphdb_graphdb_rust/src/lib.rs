use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::collections::HashMap;

#[pyfunction]
fn map_edges(
    _py: Python<'_>,
    edges: Vec<Bound<'_, PyAny>>,
    id_map: HashMap<i64, usize>,
) -> PyResult<(Vec<usize>, Vec<usize>, HashMap<i64, (usize, usize)>, Vec<i64>)> {
    let mut rows = Vec::new();
    let mut columns = Vec::new();
    let mut edge_id_to_coords = HashMap::new();
    let mut relevant_edge_ids = Vec::new();

    for edge in edges {
        let edge_dict = edge.cast::<PyDict>()?.clone();
        
        let src_id: i64 = edge_dict.get_item("_src")?.ok_or_else(|| PyErr::new::<pyo3::exceptions::PyKeyError, _>("_src not found"))?.extract()?;
        let dest_id: i64 = edge_dict.get_item("_dest")?.ok_or_else(|| PyErr::new::<pyo3::exceptions::PyKeyError, _>("_dest not found"))?.extract()?;
        let e_id: i64 = edge_dict.get_item("_id")?.ok_or_else(|| PyErr::new::<pyo3::exceptions::PyKeyError, _>("_id not found"))?.extract()?;
        
        if let (Some(&src), Some(&dest)) = (id_map.get(&src_id), id_map.get(&dest_id)) {
            rows.push(src);
            columns.push(dest);
            edge_id_to_coords.insert(e_id, (src, dest));
            relevant_edge_ids.push(e_id);
        }
    }

    Ok((rows, columns, edge_id_to_coords, relevant_edge_ids))
}

#[pyfunction]
fn build_mode() -> &'static str {
    if cfg!(debug_assertions) {
        "debug"
    } else {
        "release"
    }
}

#[pymodule]
fn notagraphdb_graphdb_rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(map_edges, m)?)?;
    m.add_function(wrap_pyfunction!(build_mode,m)?)?;
    Ok(())
}