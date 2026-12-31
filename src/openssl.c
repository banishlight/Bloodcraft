/* What online mode needs from OpenSSL 3: a key pair, AES-128 in CFB8 mode, and TLS to Mojang.
 *
 * OpenSSL is only loaded when `online_open` is called. An offline server never pays for it, or needs to have it.
 * That is also why the functions are declared here, not taken from its headers. They have been the same in every
 * version 3.
 *
 * `online_open` must be done before any other thread calls anything here. After that every function may be called from any
 * thread, except that each `way` and `tls` belongs to one thread at a time. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define FUNCTIONS(X) \
    X(crypto, void *, EVP_PKEY_Q_keygen, (void *, const char *, const char *, ...)) \
    X(crypto, void, EVP_PKEY_free, (void *)) \
    X(crypto, int, i2d_PUBKEY, (const void *, unsigned char **)) \
    X(crypto, void *, EVP_PKEY_CTX_new, (void *, void *)) \
    X(crypto, void, EVP_PKEY_CTX_free, (void *)) \
    X(crypto, int, EVP_PKEY_decrypt_init, (void *)) \
    X(crypto, int, EVP_PKEY_CTX_set_rsa_padding, (void *, int)) \
    X(crypto, int, EVP_PKEY_decrypt, (void *, unsigned char *, size_t *, const unsigned char *, size_t)) \
    X(crypto, void *, EVP_CIPHER_CTX_new, (void)) \
    X(crypto, void, EVP_CIPHER_CTX_free, (void *)) \
    X(crypto, const void *, EVP_aes_128_cfb8, (void)) \
    X(crypto, int, EVP_CipherInit_ex, (void *, const void *, void *, const unsigned char *, const unsigned char *, int)) \
    X(crypto, int, EVP_CipherUpdate, (void *, unsigned char *, int *, const unsigned char *, int)) \
    X(crypto, unsigned long, ERR_get_error, (void)) \
    X(crypto, void, ERR_error_string_n, (unsigned long, char *, size_t)) \
    X(crypto, void, ERR_clear_error, (void)) \
    X(crypto, void, OPENSSL_cleanse, (void *, size_t)) \
    X(crypto, const char *, X509_verify_cert_error_string, (long)) \
    X(ssl, const void *, TLS_client_method, (void)) \
    X(ssl, void *, SSL_CTX_new, (const void *)) \
    X(ssl, void, SSL_CTX_free, (void *)) \
    X(ssl, long, SSL_CTX_ctrl, (void *, int, long, void *)) \
    X(ssl, int, SSL_CTX_set_default_verify_paths, (void *)) \
    X(ssl, void, SSL_CTX_set_verify, (void *, int, void *)) \
    X(ssl, void *, SSL_new, (void *)) \
    X(ssl, void, SSL_free, (void *)) \
    X(ssl, int, SSL_set_fd, (void *, int)) \
    X(ssl, long, SSL_ctrl, (void *, int, long, void *)) \
    X(ssl, int, SSL_set1_host, (void *, const char *)) \
    X(ssl, int, SSL_connect, (void *)) \
    X(ssl, int, SSL_read, (void *, void *, int)) \
    X(ssl, int, SSL_write, (void *, const void *, int)) \
    X(ssl, int, SSL_shutdown, (void *)) \
    X(ssl, int, SSL_get_error, (const void *, int)) \
    X(ssl, long, SSL_get_verify_result, (const void *))

#define DECLARE(lib, result, name, args) static result(*p_##name) args;
FUNCTIONS(DECLARE)
#undef DECLARE

/* From OpenSSL's headers. */
enum {
    RSA_PKCS1_PADDING = 1,
    SSL_VERIFY_PEER = 1,
    SSL_ERROR_WANT_READ = 2,
    SSL_ERROR_WANT_WRITE = 3,
    SSL_ERROR_ZERO_RETURN = 6,
    SSL_CTRL_MODE = 33,
    SSL_CTRL_SET_TLSEXT_HOSTNAME = 55,
    SSL_CTRL_SET_MIN_PROTO_VERSION = 123,
    SSL_MODE_ENABLE_PARTIAL_WRITE = 1,
    SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER = 2,
    SSL_MODE_RELEASE_BUFFERS = 16,
    TLS1_2 = 0x0303,
};

/* Puts why OpenSSL refused in `why`, which always ends up with a 0 at its end. */
static void explain(char *why, size_t size, const char *otherwise) {
    unsigned long e = p_ERR_get_error();
    if (e) p_ERR_error_string_n(e, why, size);
    else {
        strncpy(why, otherwise, size - 1);
        why[size - 1] = 0;
    }
    p_ERR_clear_error();
}

static int32_t load(char *why, size_t size) {
    /* `libssl` brings the `libcrypto` it was made for. */
    void *ssl = dlopen("libssl.so.3", RTLD_NOW | RTLD_LOCAL);
    void *crypto = ssl ? dlopen("libcrypto.so.3", RTLD_NOW | RTLD_LOCAL) : NULL;
    if (!crypto) {
        const char *e = dlerror();
        strncpy(why, e ? e : "it can't be loaded", size - 1);
        why[size - 1] = 0;
        return 0;
    }
#define LOAD(lib, result, name, args) \
    *(void **)&p_##name = dlsym(lib, #name); \
    if (!p_##name) { \
        strncpy(why, "it lacks " #name, size - 1); \
        why[size - 1] = 0; \
        return 0; \
    }
    FUNCTIONS(LOAD)
#undef LOAD
    return 1;
}

/* Loads OpenSSL, unless it is. 1, or 0 and why not. */
int32_t online_open(char *why, size_t size) {
    static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
    static int loaded;
    if (size == 0) return 0;
    pthread_mutex_lock(&lock);
    if (!loaded) loaded = load(why, size);
    int32_t is = loaded;
    pthread_mutex_unlock(&lock);
    return is;
}

/* Makes an RSA key pair of 1,024 bits, as vanilla does. */
void *online_key_new(void) { return p_EVP_PKEY_Q_keygen(NULL, NULL, "RSA", (size_t)1024); }

void online_key_free(void *key) { p_EVP_PKEY_free(key); }

/* Writes the public half as DER, and returns its length. 0 if it doesn't fit. */
uint64_t online_key_public(void *key, uint8_t *out, size_t size) {
    int n = p_i2d_PUBKEY(key, NULL);
    if (n <= 0 || (size_t)n > size) return 0;
    unsigned char *end = out;
    return p_i2d_PUBKEY(key, &end) == n ? (uint64_t)n : 0;
}

/* Decrypts what a client encrypted with the public key. Returns its length, or -1. */
int64_t online_key_open(void *key, const uint8_t *in, size_t in_size, uint8_t *out, size_t size) {
    unsigned char all[128];
    size_t n = sizeof all;
    int64_t got = -1;
    void *ctx = p_EVP_PKEY_CTX_new(key, NULL);
    if (ctx && p_EVP_PKEY_decrypt_init(ctx) > 0 && p_EVP_PKEY_CTX_set_rsa_padding(ctx, RSA_PKCS1_PADDING) > 0 &&
        p_EVP_PKEY_decrypt(ctx, all, &n, in, in_size) > 0 && n <= size) {
        memcpy(out, all, n);
        got = (int64_t)n;
    }
    p_EVP_PKEY_CTX_free(ctx);
    p_OPENSSL_cleanse(all, sizeof all);
    p_ERR_clear_error();
    return got;
}

/* Starts one direction of a connection. NULL if there is no memory. */
void *online_way_new(const uint8_t *secret, size_t size, uint32_t decrypts) {
    if (size != 16) return NULL;
    void *way = p_EVP_CIPHER_CTX_new();
    if (way && p_EVP_CipherInit_ex(way, p_EVP_aes_128_cfb8(), NULL, secret, secret, !decrypts) > 0) return way;
    p_EVP_CIPHER_CTX_free(way);
    p_ERR_clear_error();
    return NULL;
}

/* Encrypts or decrypts the next bytes in place. 1 if that went well. */
int32_t online_way_run(void *way, uint8_t *data, size_t n) {
    int done = 0;
    if (n == 0) return 1;
    if (n <= INT32_MAX && p_EVP_CipherUpdate(way, data, &done, data, (int)n) > 0 && (size_t)done == n) return 1;
    p_ERR_clear_error();
    return 0;
}

void online_way_free(void *way) { p_EVP_CIPHER_CTX_free(way); }

/* What every TLS connection shares: the certificates this machine trusts. NULL, and why, if it can't be made.
 *
 * Call it on the thread that uses the connections. OpenSSL can't be told to write to a closed socket without the SIGPIPE
 * that would end the server, so it is blocked on that thread from here on. */
void *online_tls_open(char *why, size_t size) {
    sigset_t pipe;
    sigemptyset(&pipe);
    sigaddset(&pipe, SIGPIPE);
    pthread_sigmask(SIG_BLOCK, &pipe, NULL);
    p_ERR_clear_error();
    void *ctx = p_SSL_CTX_new(p_TLS_client_method());
    if (ctx && p_SSL_CTX_ctrl(ctx, SSL_CTRL_SET_MIN_PROTO_VERSION, TLS1_2, NULL) > 0 &&
        p_SSL_CTX_set_default_verify_paths(ctx) > 0) {
        p_SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
        p_SSL_CTX_ctrl(ctx, SSL_CTRL_MODE,
                       SSL_MODE_ENABLE_PARTIAL_WRITE | SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER | SSL_MODE_RELEASE_BUFFERS, NULL);
        return ctx;
    }
    explain(why, size, "no memory");
    p_SSL_CTX_free(ctx);
    return NULL;
}

void online_tls_close(void *ctx) { p_SSL_CTX_free(ctx); }

/* Starts TLS over a connected socket that doesn't block. It never closes the socket. */
void *online_tls_new(void *ctx, int32_t fd, const char *name, size_t length) {
    char host[256];
    if (length == 0 || length >= sizeof host || memchr(name, 0, length)) return NULL;
    memcpy(host, name, length);
    host[length] = 0;
    void *s = p_SSL_new(ctx);
    if (s && p_SSL_set1_host(s, host) > 0 && p_SSL_ctrl(s, SSL_CTRL_SET_TLSEXT_HOSTNAME, 0, (void *)host) > 0 && p_SSL_set_fd(s, fd) > 0)
        return s;
    p_SSL_free(s);
    p_ERR_clear_error();
    return NULL;
}

/* These return how much was done, or one of the numbers below. */
enum { WANTS_READ = -1, WANTS_WRITE = -2, ENDED = -3, FAILED = -4 };

static int32_t outcome(void *s, int n, char *why, size_t size) {
    int e = p_SSL_get_error(s, n);
    if (e == SSL_ERROR_WANT_READ) return WANTS_READ;
    if (e == SSL_ERROR_WANT_WRITE) return WANTS_WRITE;
    if (e == SSL_ERROR_ZERO_RETURN) return ENDED;
    long bad = p_SSL_get_verify_result(s);
    if (bad) {
        strncpy(why, p_X509_verify_cert_error_string(bad), size - 1);
        why[size - 1] = 0;
        p_ERR_clear_error();
    } else {
        explain(why, size, "the connection broke");
    }
    return FAILED;
}

/* Agrees on keys and checks the certificate. 1 once done. */
int32_t online_tls_greet(void *s, char *why, size_t size) {
    p_ERR_clear_error();
    int n = p_SSL_connect(s);
    int32_t end = n == 1 ? 1 : outcome(s, n, why, size);
    return end;
}

int32_t online_tls_write(void *s, const uint8_t *data, size_t n, char *why, size_t size) {
    p_ERR_clear_error();
    int done = p_SSL_write(s, data, n > 65536 ? 65536 : (int)n);
    int32_t end = done > 0 ? done : outcome(s, done, why, size);
    return end;
}

int32_t online_tls_read(void *s, uint8_t *out, size_t n, char *why, size_t size) {
    p_ERR_clear_error();
    int done = p_SSL_read(s, out, n > 65536 ? 65536 : (int)n);
    int32_t end = done > 0 ? done : outcome(s, done, why, size);
    return end;
}

void online_tls_free(void *s) { p_SSL_free(s); }
