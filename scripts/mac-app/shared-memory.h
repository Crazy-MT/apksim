// Android NDK shared memory for the standalone guest. Seals preserve existing
// mappings while prohibiting new writable mappings after setProt(PROT_READ).
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
static int shared_create(const char *name, size_t size) {
  if (!size || size > INT64_MAX) { errno = EINVAL; return -1; }
  int fd = memfd_create(name && strlen(name) <= 249 ? name : "ashmem", MFD_CLOEXEC | MFD_ALLOW_SEALING);
  if (fd >= 0 && (ftruncate(fd, size) || fcntl(fd, F_ADD_SEALS, F_SEAL_GROW | F_SEAL_SHRINK))) {
    int error = errno;
    close(fd);
    errno = error;
    return -1;
  }
  return fd;
}
static size_t shared_size(int fd) {
  struct stat s;
  return fstat(fd, &s) == 0 ? s.st_size : 0;
}
static int shared_protect(int fd, int prot) {
  if (prot == PROT_READ) return fcntl(fd, F_ADD_SEALS, F_SEAL_FUTURE_WRITE);
  int seals = fcntl(fd, F_GET_SEALS);
  if (seals < 0) return -1;
  if (prot == (PROT_READ | PROT_WRITE) && !(seals & F_SEAL_FUTURE_WRITE)) return 0;
  errno = EINVAL;
  return -1;
}

// Older libashmem clients use the Android ioctl after ASharedMemory_create.
#include <sys/ioctl.h>
static int shared_ioctl(int fd, unsigned long op, unsigned long value) {
  if (_IOC_TYPE(op) == 0x77 && fcntl(fd, F_GET_SEALS) >= 0) {
    switch (_IOC_NR(op)) {
      case 4: return (int)shared_size(fd);
      case 5: return shared_protect(fd, (int)value);
      case 6: return (fcntl(fd, F_GET_SEALS) & F_SEAL_FUTURE_WRITE) ? PROT_READ : (PROT_READ | PROT_WRITE);
    }
  }
  return ioctl(fd, op, value);
}
