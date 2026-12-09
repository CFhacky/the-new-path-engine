//! The kernel executable: one JSON request per line on stdin, one reply per
//! line on stdout (the library's `serve`).
fn main() -> std::io::Result<()> {
    new_path_kernel::serve()
}
