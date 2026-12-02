// thread_name.h - names the calling thread, so tools that list a process's
// threads (htop with "Show custom thread names", ps -L, top -H) say what
// each one does. Every thread maxibitx starts calls it first thing, with a
// name under 16 characters beginning "mx-"; the main thread keeps the
// program's name, "maxibitx".

#ifndef THREAD_NAME_H
#define THREAD_NAME_H

#include <sys/prctl.h>

static inline void thread_name(const char *name) {
  prctl(PR_SET_NAME, name, 0, 0, 0); // the kernel keeps the first 15 characters
}

#endif /* THREAD_NAME_H */
