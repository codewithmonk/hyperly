mod engine;
mod error;
mod fetch;
mod runtime;

use pyo3::prelude::*;

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    // Share one runtime between the sync path and the asyncio bridge.
    let _ = pyo3_async_runtimes::tokio::init_with_runtime(runtime::runtime());
    error::register(m)?;
    m.add_class::<engine::Engine>()?;
    Ok(())
}
