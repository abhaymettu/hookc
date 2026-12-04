/* The subcommands beside run mode, and what they share with it. */
#ifndef HOOKC_CMDS_H
#define HOOKC_CMDS_H

#include "json.h"

#include <stddef.h>

#define MAX_STDIN (4 * 1024 * 1024)

/* Up to MAX_STDIN + 1 bytes of stdin; *more when stdin may hold bytes not read (oversized, or a read error). */
char *read_stdin(size_t *len, int *more);

int compact_main(int argc, char **argv);
int audit_main(int argc, char **argv);

/* Compactor modes (a bit per log family). */
enum { M_PYTEST = 1, M_CARGO = 2, M_JEST = 4, M_MAKE = 8, M_DIFF = 16, M_AUTO = 31 };

/* Compact text that is valid UTF-8 without NUL (DESIGN.md, Compactor steps 1 to 5) into out. */
void compact_text(const char *in, size_t n, int mode, jbuf *out);

#endif
