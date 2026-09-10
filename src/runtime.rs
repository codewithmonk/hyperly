use std::sync::OnceLock;
use tokio::runtime::Runtime;

struct Rt {
    rt: Runtime,
    pid: u32,
}

static RT: OnceLock<Rt> = OnceLock::new();

fn get() -> &'static Rt {
    RT.get_or_init(|| Rt {
        rt: tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .thread_name("hyperly-io")
            .build()
            .expect("tokio runtime"),
        pid: std::process::id(),
    })
}

/// Process-wide multi-thread runtime, created on first use.
pub fn runtime() -> &'static Runtime {
    &get().rt
}

/// False in a forked child: the runtime's threads did not survive the fork.
pub fn same_process() -> bool {
    get().pid == std::process::id()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn runtime_is_singleton() {
        assert!(std::ptr::eq(runtime(), runtime()));
        assert!(same_process());
    }
}
