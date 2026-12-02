#ifdef __cplusplus
#include <boost/filesystem/operations.hpp>
namespace boost {
namespace filesystem {
inline std::string basename(const path& p) { return p.stem().string(); }
inline std::string extension(const path& p) { return p.extension().string(); }
struct copy_option {
    static constexpr copy_options overwrite_if_exists = copy_options::overwrite_existing;
    static constexpr copy_options fail_if_exists = copy_options::none;
};
} // namespace filesystem
} // namespace boost
#define is_complete() is_absolute()
#endif
