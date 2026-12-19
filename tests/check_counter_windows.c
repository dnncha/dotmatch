#define main dotmatch_cli_entry
#include "../src/qda.c"
#undef main

int verify_windows(const char *library, const char *observations, size_t count, size_t width, int k, int *actual) {
    seq_table table = {0};
    hamming_lookup lookup = {0};
    int result = -1;
    if (read_target_table(library, &table) || !table.count) goto cleanup;
    size_t length = table.records[0].len;
    if (length > width || (k != 0 && k != 1)) goto cleanup;
    if (!compact_dictionary_build(&table, length, k, &lookup)) goto cleanup;
    size_t at = 0;
    for (size_t i = 0; i < count; ++i) {
        const char *s = observations + i * width;
        for (size_t pos = 0; pos <= width - length; ++pos) {
            uint64_t code = 0;
            if (!dna2_code_local(s + pos, length, &code)) {
                actual[at++] = -3;
                continue;
            }
            int target = guide_counter_lookup_target(&lookup, code, k);
            if (k && target < 0 && compact_search(&lookup.compact, code, 0).near == COMPACT_TIE) {
                target = COMPACT_TIE;
            }
            actual[at++] = target;
        }
    }
    result = 0;
cleanup:
    free_hamming_lookup(&lookup);
    free_table(&table);
    return result;
}
