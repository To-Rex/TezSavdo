/* tinyasr C-API uchun kichik qatlam (TezSavdo).
 *
 * Nega kerak: tinyasr `staticlib` beradi (`libtinyasr.a`) — uni Python `ctypes` bilan yuklab bo'lmaydi.
 * Shu fayl statik kutubxonaga bog'lanib, bitta umumiy kutubxona (`libtinyasr_ffi.so` / `.dylib`) yasaydi va
 * Python uchun sodda, barqaror interfeys beradi:
 *
 *   uint32_t    mx_asr_version(void);
 *   int         mx_asr_configure(const char *asr, const char *vad, uint32_t threads);
 *   void        mx_asr_reset(void);                // modelni bo'shatadi va qayta urinishga ruxsat beradi
 *   const char *mx_asr_info(void);                 // JSON: {version, ready, asr, vad, langs:[...]}
 *   char       *mx_asr_transcribe(const float *pcm, size_t n, const char *langs, uint32_t beam,
 *                                 char *err, size_t err_len);   // chunk JSON'lari, "\n" bilan; xato — NULL
 *   void        mx_asr_free(char *p);
 *
 * Har bir chaqiruvchi ip uchun model alohida nusxada yuklanadi va keshda qoladi — tanishlar parallel
 * bajariladi (model obyekti ip-xavfsiz bo'lgani uchun bitta nusxa bo'lishilmaydi). Xato hech qachon
 * jarayonni yiqitmaydi — sabab `err` buferiga yoziladi.
 */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "tinyasr.h"

#define MX_PATH 4096
#define MX_ERR 512

/* Har bir chaqiruvchi ip (Python ThreadPool worker) uchun alohida model nusxasi. tinyasr modeli
 * ip-xavfsiz emas, shuning uchun bitta global model mutex bilan ketma-ket ishlatilardi — bir necha
 * foydalanuvchi bir vaqtda gapirsa navbat uzayardi. Endi har bir ip o'z modelini yuklaydi (model
 * ~37 MB, odatda 2–4 ip): tanishlar parallel, bir-birini kutmaydi. */
typedef struct mx_ctx {
    unsigned long gen;
    char asr[MX_PATH];
    char vad[MX_PATH];
    tinyasr_models *models;
    int tried;
    char err[MX_ERR];
    char info[8192];
} mx_ctx;

static pthread_mutex_t g_cfg_mu = PTHREAD_MUTEX_INITIALIZER;
static char g_asr[MX_PATH] = {0};
static char g_vad[MX_PATH] = {0};
static uint32_t g_threads = 0;
static unsigned long g_gen = 1;
static __thread mx_ctx *t_ctx = NULL;

uint32_t mx_asr_version(void) { return tinyasr_version(); }

static void set_err(char *err, size_t len, const char *text) {
    if (err != NULL && len > 0) {
        snprintf(err, len, "%s", text != NULL ? text : "");
    }
}

static int read_file(const char *path, uint8_t **out, size_t *len) {
    FILE *f = fopen(path, "rb");
    long size;
    if (f == NULL) return 0;
    if (fseek(f, 0, SEEK_END) != 0 || (size = ftell(f)) <= 0 || fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return 0;
    }
    *out = (uint8_t *)malloc((size_t)size);
    if (*out == NULL) {
        fclose(f);
        return 0;
    }
    if (fread(*out, 1, (size_t)size, f) != (size_t)size) {
        free(*out);
        *out = NULL;
        fclose(f);
        return 0;
    }
    fclose(f);
    *len = (size_t)size;
    return 1;
}

static void ctx_clear(mx_ctx *c) {
    if (c == NULL) return;
    if (c->models != NULL) {
        tinyasr_free(c->models);
        c->models = NULL;
    }
    c->tried = 0;
    c->err[0] = 0;
    c->info[0] = 0;
}

static int ctx_ensure(mx_ctx *c, uint32_t threads) {
    if (c->models != NULL) return 1;
    if (c->tried) return 0;                        /* bir marta urinamiz: buzilgan faylni har so'rovda qayta o'qimaymiz */
    c->tried = 1;
    if (c->asr[0] == 0 || c->vad[0] == 0) {
        snprintf(c->err, sizeof c->err, "model yo'llari berilmagan");
        return 0;
    }
    uint8_t *asr = NULL, *vad = NULL;
    size_t asr_len = 0, vad_len = 0;
    if (!read_file(c->asr, &asr, &asr_len)) {
        snprintf(c->err, sizeof c->err, "recognizer fayli o'qilmadi: %s", c->asr);
        return 0;
    }
    if (!read_file(c->vad, &vad, &vad_len)) {
        free(asr);
        snprintf(c->err, sizeof c->err, "VAD fayli o'qilmadi: %s", c->vad);
        return 0;
    }
    char reason[MX_ERR] = {0};
    c->models = tinyasr_load(asr, asr_len, vad, vad_len, reason, sizeof reason);
    free(asr);
    free(vad);
    if (c->models == NULL) {
        snprintf(c->err, sizeof c->err, "model yuklanmadi: %s", reason);
        return 0;
    }
    if (threads > 1) tinyasr_set_threads(c->models, threads);
    c->err[0] = 0;
    return 1;
}

static mx_ctx *ctx_get(void) {
    char asr[MX_PATH], vad[MX_PATH];
    uint32_t threads;
    unsigned long gen;
    pthread_mutex_lock(&g_cfg_mu);
    memcpy(asr, g_asr, sizeof asr);
    memcpy(vad, g_vad, sizeof vad);
    threads = g_threads;
    gen = g_gen;
    pthread_mutex_unlock(&g_cfg_mu);

    if (t_ctx == NULL) {
        t_ctx = (mx_ctx *)calloc(1, sizeof(mx_ctx));
        if (t_ctx == NULL) return NULL;
    }
    mx_ctx *c = t_ctx;
    if (c->gen != gen || strncmp(c->asr, asr, MX_PATH - 1) != 0 || strncmp(c->vad, vad, MX_PATH - 1) != 0) {
        ctx_clear(c);
        c->gen = gen;
        snprintf(c->asr, sizeof c->asr, "%s", asr);
        snprintf(c->vad, sizeof c->vad, "%s", vad);
    }
    ctx_ensure(c, threads);
    return c;
}

int mx_asr_configure(const char *asr, const char *vad, uint32_t threads) {
    int changed = 0;
    pthread_mutex_lock(&g_cfg_mu);
    if (asr != NULL && strncmp(g_asr, asr, MX_PATH - 1) != 0) {
        snprintf(g_asr, sizeof g_asr, "%s", asr);
        changed = 1;
    }
    if (vad != NULL && strncmp(g_vad, vad, MX_PATH - 1) != 0) {
        snprintf(g_vad, sizeof g_vad, "%s", vad);
        changed = 1;
    }
    if (threads > 0 && threads != g_threads) {
        g_threads = threads;
        changed = 1;
    }
    if (changed) g_gen += 1;
    pthread_mutex_unlock(&g_cfg_mu);
    if (changed && t_ctx != NULL) {
        ctx_clear(t_ctx);                           /* boshqa iplar keyingi chaqiruvda o'z gen'ini yangilaydi */
        t_ctx->gen = 0;
    }
    return 1;
}

static void json_escape(const char *src, char *dst, size_t len) {
    size_t j = 0;
    if (len == 0) return;
    for (size_t i = 0; src != NULL && src[i] != 0 && j + 2 < len; i++) {
        unsigned char c = (unsigned char)src[i];
        if (c == '"' || c == '\\') {
            dst[j++] = '\\';
            dst[j++] = (char)c;
        } else if (c < 0x20) {
            dst[j++] = ' ';
        } else {
            dst[j++] = (char)c;
        }
    }
    dst[j] = 0;
}

const char *mx_asr_info(void) {
    mx_ctx *c = ctx_get();
    if (c == NULL) return "";
    if (c->info[0] == 0) {
        char asr[MX_PATH], vad[MX_PATH];
        json_escape(c->asr, asr, sizeof asr);
        json_escape(c->vad, vad, sizeof vad);
        if (c->models != NULL) {
            char langs[4096];
            size_t used = 0;
            langs[0] = 0;
            uint32_t count = tinyasr_lang_count(c->models);
            for (uint32_t i = 0; i < count && used + 64 < sizeof langs; i++) {
                const char *code = tinyasr_lang(c->models, i);
                used += (size_t)snprintf(langs + used, sizeof langs - used, "%s\"%s\"", i == 0 ? "" : ",", code ? code : "");
            }
            snprintf(c->info, sizeof c->info,
                     "{\"version\":%u,\"ready\":true,\"asr\":\"%s\",\"vad\":\"%s\",\"langs\":[%s]}",
                     (unsigned)tinyasr_version(), asr, vad, langs);
        } else {
            char err[MX_ERR];
            json_escape(c->err[0] ? c->err : "model yuklanmagan", err, sizeof err);
            snprintf(c->info, sizeof c->info,
                     "{\"version\":%u,\"ready\":false,\"asr\":\"%s\",\"vad\":\"%s\",\"langs\":[],\"error\":\"%s\"}",
                     (unsigned)tinyasr_version(), asr, vad, err);
        }
    }
    return c->info;
}

void mx_asr_reset(void) {
    pthread_mutex_lock(&g_cfg_mu);
    g_gen += 1;
    pthread_mutex_unlock(&g_cfg_mu);
    if (t_ctx != NULL) {
        ctx_clear(t_ctx);
        t_ctx->gen = 0;
    }
}

char *mx_asr_transcribe(const float *pcm, size_t n, const char *langs, uint32_t beam, char *err, size_t err_len) {
    set_err(err, err_len, "");
    if (pcm == NULL || n == 0) {
        set_err(err, err_len, "ovoz bo'sh");
        return NULL;
    }
    mx_ctx *c = ctx_get();
    if (c == NULL) {
        set_err(err, err_len, "xotira yetmadi");
        return NULL;
    }
    if (c->models == NULL) {
        set_err(err, err_len, c->err[0] ? c->err : "model yuklanmagan");
        return NULL;
    }
    tinyasr_file *file = tinyasr_file_new(c->models, pcm, n, (langs != NULL && langs[0] != 0) ? langs : NULL, beam);
    if (file == NULL) {
        set_err(err, err_len, "transkripsiya boshlanmadi");
        return NULL;
    }
    size_t cap = 4096, used = 0;
    char *out = (char *)malloc(cap);
    if (out == NULL) {
        tinyasr_file_free(file);
        set_err(err, err_len, "xotira yetmadi");
        return NULL;
    }
    out[0] = 0;
    const char *piece;
    while ((piece = tinyasr_file_next(file)) != NULL) {
        size_t len = strlen(piece);
        if (used + len + 2 >= cap) {
            while (used + len + 2 >= cap) cap *= 2;
            char *grown = (char *)realloc(out, cap);
            if (grown == NULL) {
                free(out);
                tinyasr_file_free(file);
                set_err(err, err_len, "xotira yetmadi");
                return NULL;
            }
            out = grown;
        }
        if (used > 0) out[used++] = '\n';
        memcpy(out + used, piece, len);
        used += len;
        out[used] = 0;
    }
    tinyasr_file_free(file);
    return out;
}

void mx_asr_free(char *p) { free(p); }
