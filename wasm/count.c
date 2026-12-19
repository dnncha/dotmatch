#include "qdalign.h"
#include <stdint.h>
#include <stdlib.h>

enum { BATCH = 4096, MAX_WIDTH = 32, MAX_ROWS = 100000 };
enum { UNMATCHED = -1, TIED = -2 };
static char *dictionary;
static const char *windows[BATCH];
static size_t lengths[BATCH];
static char batch[BATCH * MAX_WIDTH];
static qdaln_match_result matches[BATCH];
static int32_t decisions[BATCH][3];
static qdaln_index *index_handle;
static size_t n_rows;
static size_t width;

void dm_reset(void) {
    free(dictionary);
    dictionary = NULL;
    qdaln_index_free(index_handle);
    index_handle = NULL;
    n_rows = 0;
    width = 0;
}

char *dm_targets(size_t count, size_t span) {
    dm_reset();
    if (!count || count > MAX_ROWS || !span || span > MAX_WIDTH) return NULL;
    n_rows = count;
    width = span;
    dictionary = malloc(count * span);
    return dictionary;
}

char *dm_build(void) {
    if (!dictionary || index_handle) return NULL;
    const char **rows = malloc(n_rows * sizeof(*rows));
    size_t *spans = malloc(n_rows * sizeof(*spans));
    if (rows && spans) {
        for (size_t i = 0; i < n_rows; ++i) {
            rows[i] = dictionary + i * width;
            spans[i] = width;
        }
        index_handle = qdaln_index_build(rows, spans, n_rows);
    }
    free(spans);
    free(rows);
    free(dictionary);
    dictionary = NULL;
    if (!index_handle) return NULL;
    for (size_t i = 0; i < BATCH; ++i) {
        windows[i] = batch + i * width;
        lengths[i] = width;
    }
    return batch;
}

const int32_t *dm_assign(size_t count) {
    if (!index_handle || count > BATCH) return NULL;
    if (qdaln_index_assign_hamming_stats(index_handle, windows, lengths, count, 1, matches, NULL)) return NULL;
    for (size_t i = 0; i < count; ++i) {
        qdaln_match_result r = matches[i];
        if (r.status == QDALN_MATCH_INVALID) return NULL;
        int target = r.status == QDALN_MATCH_UNIQUE ? r.target_index :
                r.status == QDALN_MATCH_AMBIGUOUS ? TIED : UNMATCHED;
        decisions[i][0] = r.best_distance == 0 ? target : UNMATCHED;
        decisions[i][1] = target;
        decisions[i][2] = r.match_count > 1 ? TIED : target;
    }
    return &decisions[0][0];
}
