/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv_history.h: the switch-history journal (schema 2) in C - the files native_history.py (the reference) and
 * lua/history.lua write, byte for byte (docs/architecture/HISTORY-JOURNAL-2026-11-01.ru.md, TODO-PERF 3.2).
 *
 *   native-history.json          state: schema-1 data without 'events' + 'tail', 'index', 'archive_lines',
 *                                'archive_bytes' (envelope {"data":..,"schema":2,"sha256":..})
 *   native-history.backup.json   the previous state
 *   native-history.events.jsonl  archive: '<sha256 hex of the JSON> <canonical JSON of the event>\n' per event
 *   native-history.v1.json       the schema-1 file a migration started from
 *   native-history.lock          flock(2) of every writer (the same lock Python and Lua take)
 *
 * Every call works in the caller's arena; nothing is kept between calls (no resident copy: Python keeps one only
 * in the diagnostic mode). Refusals carry Python's HistoryError codes (HISTORY-CORRUPT, HISTORY-STATE, ...);
 * where Python raises a plain exception (OSError, TypeError on a hand-made value) C refuses with HISTORY-IO or
 * HISTORY-VALUE instead of crashing. Local dates use localtime_r: run with the same TZ as the Python/Lua daemons.
 */
#ifndef HV_HISTORY_H
#define HV_HISTORY_H

#include "hv_json.h"
#include "hv_err.h"

#define HV_HISTORY_TAIL 100
#define HV_HISTORY_RETENTION_BYTES (2 * 1024 * 1024)
#define HV_HISTORY_COMPACT_BYTES (HV_HISTORY_RETENTION_BYTES + HV_HISTORY_RETENTION_BYTES / 4)
#define HV_HISTORY_STATE_BYTES (3 * 1024 * 1024)
#define HV_HISTORY_READ_BYTES (4 * 1024 * 1024)
#define HV_HISTORY_ARCHIVE_READ_BYTES (8 * 1024 * 1024)
#define HV_HISTORY_LINE_OVERHEAD 66

typedef struct hv_history {
    char dir[512];
    char path[600], backup[600], archive[600], v1[600], lock[600];
    int limit;              /* 1..10000 */
    int detail_days;        /* 1..30 */
    /* bounds (the shipped values by default; tests shrink them like the Python/Lua differential tests) */
    int tail;
    long long retention_bytes, compact_bytes;
    double wall;            /* < 0: time(); else the clock of migrate()'s returns_since and of a missing `now` */
    int restored;           /* the last read came from the backup */
} hv_history;

/* HISTORY-RETENTION / HISTORY-LIMIT / HISTORY-PATH (directory too long) */
int hv_history_init(hv_history *h, const char *directory, int limit, int detail_days, hv_err *e);

/* History.record(value, now): *recorded = 1 (new event), 0 (the same publication again). now: a JSON number
 * (int or float, kept as given like Python) or NULL for the wall clock. Takes the history lock. */
int hv_history_record(hv_history *h, hv_arena *a, const jv *value, const jv *now, int *recorded, hv_err *e);
/* History.load(): schema-1 shaped data with 'events' (the export/reset view); NULL on refusal */
jv *hv_history_load(hv_history *h, hv_arena *a, hv_err *e);
/* History.load_state(): the state for the page (a schema-1 file converted in memory only); NULL on refusal */
jv *hv_history_state(hv_history *h, hv_arena *a, hv_err *e);
/* History.public(now=now): the page's projection (state only); now NULL = the state's last_time, else the clock */
jv *hv_history_public(hv_history *h, hv_arena *a, const jv *now, hv_err *e);
/* History.store(data): replace the whole history by schema-1 shaped data (statistics reset). No lock taken:
 * the caller holds it (hv_history_lock), as in Python. */
int hv_history_store(hv_history *h, hv_arena *a, jv *data, hv_err *e);
/* the writers' lock: returns an fd >= 0 (release with hv_history_unlock) or -1 */
int hv_history_lock(hv_history *h, hv_err *e);
void hv_history_unlock(int fd);
/* 0 (default): wait for the lock as long as it takes (Python/Lua behaviour); > 0: give up after that many ms with
 * HISTORY-LOCK-BUSY (hv-history record on the router: the calling Lua daemon then writes the event itself) */
extern long hv_history_lock_wait_ms;

/* pieces shared with the tests */
int hv_history_archive_line(hv_arena *a, const jv *event, char **line, size_t *len, hv_err *e);
typedef struct hv_archive_entry { double sequence; const char *line; size_t len; } hv_archive_entry;
/* the verified complete lines of an archive text in file order (torn tail and bad lines skipped) */
size_t hv_history_archive_entries(hv_arena *a, const char *raw, size_t n, hv_archive_entry **out);

/* fault injection for the tests: the n-th durable step (atomic write, rename, append) of this process fails
 * with HISTORY-CRASH before it happens (an append writes half of its bytes first: a torn line). 0 = off. */
extern long hv_history_crash_at;

#endif
