/* Link-time fault injection around the actual POSIX writer used in firmware. */
#include <errno.h>
#include <stddef.h>
#include <sys/types.h>
#include <unistd.h>

static int failure, writes, syncs;

void store_test_failure(int mode)
{
    failure = mode;
    writes = syncs = 0;
}

ssize_t __real_write(int fd, const void *buffer, size_t length);
int __real_fsync(int fd);
int __real_rename(const char *source, const char *destination);

ssize_t __wrap_write(int fd, const void *buffer, size_t length)
{
    ++writes;
    if (failure == 1 && writes >= 3) {errno = ENOSPC; return -1;}
    if (failure == 2) {
        if (writes == 1) {errno = EINTR; return -1;}
        if (length > 7) length = 7;
    }
    return __real_write(fd, buffer, length);
}

int __wrap_fsync(int fd)
{
    ++syncs;
    if ((failure == 3 && syncs == 1) || (failure == 4 && syncs == 2)) {
        errno = EIO;
        return -1;
    }
    return __real_fsync(fd);
}

int __wrap_rename(const char *source, const char *destination)
{
    if (failure == 5) {errno = EIO; return -1;}
    return __real_rename(source, destination);
}
