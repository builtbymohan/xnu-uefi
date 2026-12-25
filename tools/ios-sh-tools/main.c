/*
 * dsh-tools: lightweight multi-call CLI toolkit for the minimal Darwin SSH shell.
 * Single arm64e iOS binary installed at /private/var/darwin/dsh-tools with symlinks
 * in /private/var/darwin/bin (created via `dsh-tools install-links`).
 */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <libgen.h>
#include <pwd.h>
#include <regex.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>
#include <utime.h>

extern char **environ;

static const char *const APPLETS[] = {
    "ls", "cat", "cp", "mv", "rm", "mkdir", "rmdir", "ln", "chmod",
    "touch", "head", "tail", "wc", "grep", "find", "which", "uname",
    "df", "id", "whoami", "env", "sleep", "kill", "stat", "dirname",
    "basename", "readlink", "realpath", "true", "false", "echo", "pwd",
    "dsh-tools", NULL
};

static int cmd_install_links(const char *self_path) {
    const char *dir = "/private/var/darwin/bin";
    if (mkdir(dir, 0755) != 0 && errno != EEXIST) {
        perror("mkdir /private/var/darwin/bin");
        return 1;
    }
    int count = 0;
    for (int i = 0; APPLETS[i]; i++) {
        if (strcmp(APPLETS[i], "dsh-tools") == 0) continue;
        char linkp[512];
        snprintf(linkp, sizeof(linkp), "%s/%s", dir, APPLETS[i]);
        unlink(linkp);
        if (symlink(self_path, linkp) != 0) {
            fprintf(stderr, "symlink %s -> %s: %s\n", linkp, self_path, strerror(errno));
            return 1;
        }
        count++;
    }
    printf("installed %d applets into %s -> %s\n", count, dir, self_path);
    return 0;
}

static void fmt_mode(mode_t m, char out[11]) {
    out[0] = S_ISDIR(m) ? 'd' : S_ISLNK(m) ? 'l' : S_ISCHR(m) ? 'c' :
             S_ISBLK(m) ? 'b' : S_ISFIFO(m) ? 'p' : S_ISSOCK(m) ? 's' : '-';
    out[1] = (m & S_IRUSR) ? 'r' : '-';
    out[2] = (m & S_IWUSR) ? 'w' : '-';
    out[3] = (m & S_IXUSR) ? 'x' : '-';
    out[4] = (m & S_IRGRP) ? 'r' : '-';
    out[5] = (m & S_IWGRP) ? 'w' : '-';
    out[6] = (m & S_IXGRP) ? 'x' : '-';
    out[7] = (m & S_IROTH) ? 'r' : '-';
    out[8] = (m & S_IWOTH) ? 'w' : '-';
    out[9] = (m & S_IXOTH) ? 'x' : '-';
    out[10] = '\0';
}

static void ls_print(const char *path, const char *name, bool longfmt) {
    if (!longfmt) {
        printf("%s\n", name);
        return;
    }
    struct stat st;
    if (lstat(path, &st) != 0) {
        printf("?????????? ? ? ? ? ? %s (%s)\n", name, strerror(errno));
        return;
    }
    char mode[11], tbuf[32];
    fmt_mode(st.st_mode, mode);
    struct tm *tm = localtime(&st.st_mtime);
    strftime(tbuf, sizeof(tbuf), "%b %e %H:%M", tm);
    printf("%s %3u %5u %5u %9lld %s %s", mode, (unsigned)st.st_nlink,
           (unsigned)st.st_uid, (unsigned)st.st_gid,
           (long long)st.st_size, tbuf, name);
    if (S_ISLNK(st.st_mode)) {
        char target[512];
        ssize_t n = readlink(path, target, sizeof(target) - 1);
        if (n >= 0) {
            target[n] = '\0';
            printf(" -> %s", target);
        }
    }
    putchar('\n');
}

static int cmd_ls(int argc, char **argv) {
    bool show_all = false, longfmt = false;
    int i = 1;
    while (i < argc && argv[i][0] == '-' && argv[i][1] != '\0') {
        if (strcmp(argv[i], "--") == 0) { i++; break; }
        for (const char *p = argv[i] + 1; *p; p++) {
            if (*p == 'a') show_all = true;
            else if (*p == 'l') longfmt = true;
            else if (*p == '1') { /* default */ }
            else if (*p == 'h') { /* ignored */ }
        }
        i++;
    }
    const char *def = ".";
    if (i >= argc) { argv = (char **)&def; i = 0; argc = 1; }
    int rc = 0;
    for (; i < argc; i++) {
        const char *p = argv[i];
        struct stat st;
        if (lstat(p, &st) != 0) {
            fprintf(stderr, "ls: %s: %s\n", p, strerror(errno));
            rc = 1;
            continue;
        }
        if (!S_ISDIR(st.st_mode)) {
            ls_print(p, p, longfmt);
            continue;
        }
        DIR *d = opendir(p);
        if (!d) {
            fprintf(stderr, "ls: %s: %s\n", p, strerror(errno));
            rc = 1;
            continue;
        }
        if (argc > 1) printf("%s:\n", p);
        struct dirent *de;
        while ((de = readdir(d)) != NULL) {
            if (!show_all && de->d_name[0] == '.') continue;
            char full[1024];
            snprintf(full, sizeof(full), "%s/%s", p, de->d_name);
            ls_print(full, de->d_name, longfmt);
        }
        closedir(d);
    }
    return rc;
}

static int copy_fd(int in, int out) {
    char buf[16384];
    ssize_t n;
    while ((n = read(in, buf, sizeof(buf))) > 0) {
        ssize_t off = 0;
        while (off < n) {
            ssize_t w = write(out, buf + off, (size_t)(n - off));
            if (w <= 0) return -1;
            off += w;
        }
    }
    return n < 0 ? -1 : 0;
}

static int cmd_cat(int argc, char **argv) {
    if (argc < 2) return copy_fd(STDIN_FILENO, STDOUT_FILENO) == 0 ? 0 : 1;
    int rc = 0;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-") == 0) {
            if (copy_fd(STDIN_FILENO, STDOUT_FILENO) != 0) rc = 1;
            continue;
        }
        int fd = open(argv[i], O_RDONLY);
        if (fd < 0) { fprintf(stderr, "cat: %s: %s\n", argv[i], strerror(errno)); rc = 1; continue; }
        if (copy_fd(fd, STDOUT_FILENO) != 0) rc = 1;
        close(fd);
    }
    return rc;
}

static int cmd_cp(int argc, char **argv) {
    int i = 1;
    while (i < argc && argv[i][0] == '-') i++;
    if (argc - i != 2) { fprintf(stderr, "usage: cp SRC DST\n"); return 1; }
    struct stat st;
    int in = open(argv[i], O_RDONLY);
    if (in < 0 || fstat(in, &st) != 0) {
        fprintf(stderr, "cp: %s: %s\n", argv[i], strerror(errno));
        if (in >= 0) close(in);
        return 1;
    }
    int out = open(argv[i+1], O_WRONLY | O_CREAT | O_TRUNC, st.st_mode & 0777);
    if (out < 0) {
        fprintf(stderr, "cp: %s: %s\n", argv[i+1], strerror(errno));
        close(in);
        return 1;
    }
    int rc = copy_fd(in, out);
    close(in);
    close(out);
    if (rc != 0) fprintf(stderr, "cp: write error: %s\n", strerror(errno));
    return rc == 0 ? 0 : 1;
}

static int cmd_mv(int argc, char **argv) {
    int i = 1;
    while (i < argc && argv[i][0] == '-') i++;
    if (argc - i != 2) { fprintf(stderr, "usage: mv SRC DST\n"); return 1; }
    if (rename(argv[i], argv[i+1]) == 0) return 0;
    if (errno == EXDEV) {
        char *cpv[] = { "cp", argv[i], argv[i+1], NULL };
        if (cmd_cp(3, cpv) == 0 && unlink(argv[i]) == 0) return 0;
    }
    fprintf(stderr, "mv: %s -> %s: %s\n", argv[i], argv[i+1], strerror(errno));
    return 1;
}

static int rm_rec(const char *path, bool recursive, bool force) {
    struct stat st;
    if (lstat(path, &st) != 0) {
        if (force && errno == ENOENT) return 0;
        fprintf(stderr, "rm: %s: %s\n", path, strerror(errno));
        return 1;
    }
    if (S_ISDIR(st.st_mode)) {
        if (!recursive) { fprintf(stderr, "rm: %s: is a directory\n", path); return 1; }
        DIR *d = opendir(path);
        if (!d) { fprintf(stderr, "rm: %s: %s\n", path, strerror(errno)); return 1; }
        int rc = 0;
        struct dirent *de;
        while ((de = readdir(d)) != NULL) {
            if (strcmp(de->d_name, ".") == 0 || strcmp(de->d_name, "..") == 0) continue;
            char sub[1024];
            snprintf(sub, sizeof(sub), "%s/%s", path, de->d_name);
            if (rm_rec(sub, true, force) != 0) rc = 1;
        }
        closedir(d);
        if (rmdir(path) != 0) { fprintf(stderr, "rm: %s: %s\n", path, strerror(errno)); rc = 1; }
        return rc;
    }
    if (unlink(path) != 0) {
        if (force && errno == ENOENT) return 0;
        fprintf(stderr, "rm: %s: %s\n", path, strerror(errno));
        return 1;
    }
    return 0;
}

static int cmd_rm(int argc, char **argv) {
    bool rec = false, force = false;
    int i = 1;
    while (i < argc && argv[i][0] == '-' && argv[i][1] != '\0') {
        if (strcmp(argv[i], "--") == 0) { i++; break; }
        for (const char *p = argv[i] + 1; *p; p++) {
            if (*p == 'r' || *p == 'R') rec = true;
            else if (*p == 'f') force = true;
        }
        i++;
    }
    int rc = 0;
    for (; i < argc; i++) if (rm_rec(argv[i], rec, force) != 0) rc = 1;
    return rc;
}

static int mkdir_p(const char *path) {
    char buf[1024];
    snprintf(buf, sizeof(buf), "%s", path);
    size_t len = strlen(buf);
    if (len == 0) return -1;
    if (len > 1 && buf[len - 1] == '/') buf[len - 1] = '\0';
    for (char *p = buf + 1; *p; p++) {
        if (*p == '/') {
            *p = '\0';
            if (mkdir(buf, 0755) != 0 && errno != EEXIST) return -1;
            *p = '/';
        }
    }
    return (mkdir(buf, 0755) == 0 || errno == EEXIST) ? 0 : -1;
}

static int cmd_mkdir(int argc, char **argv) {
    bool parents = false;
    int i = 1;
    while (i < argc && argv[i][0] == '-') {
        if (strcmp(argv[i], "-p") == 0) parents = true;
        i++;
    }
    int rc = 0;
    for (; i < argc; i++) {
        int r = parents ? mkdir_p(argv[i]) : mkdir(argv[i], 0755);
        if (r != 0) { fprintf(stderr, "mkdir: %s: %s\n", argv[i], strerror(errno)); rc = 1; }
    }
    return rc;
}

static int cmd_rmdir(int argc, char **argv) {
    int rc = 0;
    for (int i = 1; i < argc; i++) {
        if (rmdir(argv[i]) != 0) { fprintf(stderr, "rmdir: %s: %s\n", argv[i], strerror(errno)); rc = 1; }
    }
    return rc;
}

static int cmd_ln(int argc, char **argv) {
    bool sym = false, force = false;
    int i = 1;
    while (i < argc && argv[i][0] == '-') {
        for (const char *p = argv[i] + 1; *p; p++) {
            if (*p == 's') sym = true;
            else if (*p == 'f') force = true;
        }
        i++;
    }
    if (argc - i != 2) { fprintf(stderr, "usage: ln [-sf] TARGET LINK\n"); return 1; }
    if (force) unlink(argv[i+1]);
    int r = sym ? symlink(argv[i], argv[i+1]) : link(argv[i], argv[i+1]);
    if (r != 0) { fprintf(stderr, "ln: %s: %s\n", argv[i+1], strerror(errno)); return 1; }
    return 0;
}

static int cmd_chmod(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: chmod OCTAL FILE...\n"); return 1; }
    char *end = NULL;
    unsigned long mode = strtoul(argv[1], &end, 8);
    if (!end || *end != '\0') { fprintf(stderr, "chmod: octal mode required (e.g. 0755)\n"); return 1; }
    int rc = 0;
    for (int i = 2; i < argc; i++) {
        if (chmod(argv[i], (mode_t)mode) != 0) { fprintf(stderr, "chmod: %s: %s\n", argv[i], strerror(errno)); rc = 1; }
    }
    return rc;
}

static int cmd_touch(int argc, char **argv) {
    int rc = 0;
    for (int i = 1; i < argc; i++) {
        int fd = open(argv[i], O_WRONLY | O_CREAT, 0644);
        if (fd < 0) { fprintf(stderr, "touch: %s: %s\n", argv[i], strerror(errno)); rc = 1; continue; }
        close(fd);
        utime(argv[i], NULL);
    }
    return rc;
}

static int cmd_head(int argc, char **argv) {
    long n = 10;
    int i = 1;
    if (i < argc && strcmp(argv[i], "-n") == 0 && i + 1 < argc) { n = strtol(argv[i+1], NULL, 10); i += 2; }
    else if (i < argc && argv[i][0] == '-' && argv[i][1] >= '0' && argv[i][1] <= '9') { n = strtol(argv[i] + 1, NULL, 10); i++; }
    FILE *fp = (i < argc) ? fopen(argv[i], "r") : stdin;
    if (!fp) { fprintf(stderr, "head: %s: %s\n", argv[i], strerror(errno)); return 1; }
    char *line = NULL; size_t cap = 0; ssize_t len; long c = 0;
    while (c < n && (len = getline(&line, &cap, fp)) >= 0) { fwrite(line, 1, (size_t)len, stdout); c++; }
    free(line);
    if (fp != stdin) fclose(fp);
    return 0;
}

static int cmd_tail(int argc, char **argv) {
    long n = 10;
    int i = 1;
    if (i < argc && strcmp(argv[i], "-n") == 0 && i + 1 < argc) { n = strtol(argv[i+1], NULL, 10); i += 2; }
    else if (i < argc && argv[i][0] == '-' && argv[i][1] >= '0' && argv[i][1] <= '9') { n = strtol(argv[i] + 1, NULL, 10); i++; }
    if (n <= 0) return 0;
    FILE *fp = (i < argc) ? fopen(argv[i], "r") : stdin;
    if (!fp) { fprintf(stderr, "tail: %s: %s\n", argv[i], strerror(errno)); return 1; }
    char **ring = calloc((size_t)n, sizeof(char *));
    size_t idx = 0, total = 0;
    char *line = NULL; size_t cap = 0; ssize_t len;
    while ((len = getline(&line, &cap, fp)) >= 0) {
        free(ring[idx]);
        ring[idx] = strdup(line);
        idx = (idx + 1) % (size_t)n;
        total++;
    }
    free(line);
    if (fp != stdin) fclose(fp);
    size_t count = total < (size_t)n ? total : (size_t)n;
    size_t start = total < (size_t)n ? 0 : idx;
    for (size_t k = 0; k < count; k++) {
        size_t pos = (start + k) % (size_t)n;
        if (ring[pos]) fputs(ring[pos], stdout);
    }
    for (long k = 0; k < n; k++) free(ring[k]);
    free(ring);
    return 0;
}

static int cmd_wc(int argc, char **argv) {
    bool only_l = false, only_c = false;
    int i = 1;
    while (i < argc && argv[i][0] == '-') {
        for (const char *p = argv[i] + 1; *p; p++) {
            if (*p == 'l') only_l = true;
            else if (*p == 'c') only_c = true;
        }
        i++;
    }
    FILE *fp = (i < argc) ? fopen(argv[i], "r") : stdin;
    if (!fp) { fprintf(stderr, "wc: %s: %s\n", argv[i], strerror(errno)); return 1; }
    long lines = 0, words = 0, bytes = 0; bool inw = false; int ch;
    while ((ch = fgetc(fp)) != EOF) {
        bytes++;
        if (ch == '\n') lines++;
        if (ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r') inw = false;
        else if (!inw) { inw = true; words++; }
    }
    if (fp != stdin) fclose(fp);
    if (only_l) printf("%ld\n", lines);
    else if (only_c) printf("%ld\n", bytes);
    else printf("%8ld %8ld %8ld%s%s\n", lines, words, bytes, i < argc ? " " : "", i < argc ? argv[i] : "");
    return 0;
}

static int cmd_grep(int argc, char **argv) {
    int cflags = REG_NOSUB;
    bool invert = false, show_num = false, count_only = false;
    int i = 1;
    while (i < argc && argv[i][0] == '-' && argv[i][1] != '\0') {
        if (strcmp(argv[i], "--") == 0) { i++; break; }
        for (const char *p = argv[i] + 1; *p; p++) {
            if (*p == 'i') cflags |= REG_ICASE;
            else if (*p == 'E') cflags |= REG_EXTENDED;
            else if (*p == 'v') invert = true;
            else if (*p == 'n') show_num = true;
            else if (*p == 'c') count_only = true;
        }
        i++;
    }
    if (i >= argc) { fprintf(stderr, "usage: grep [-iEvnc] PATTERN [FILE...]\n"); return 2; }
    regex_t re;
    if (regcomp(&re, argv[i], cflags) != 0) { fprintf(stderr, "grep: bad pattern\n"); return 2; }
    i++;
    bool multi = (argc - i) > 1;
    const char *dash = "-";
    if (i >= argc) { argv = (char **)&dash; i = 0; argc = 1; }
    int matched_any = 0;
    for (; i < argc; i++) {
        FILE *fp = strcmp(argv[i], "-") == 0 ? stdin : fopen(argv[i], "r");
        if (!fp) { fprintf(stderr, "grep: %s: %s\n", argv[i], strerror(errno)); continue; }
        char *line = NULL; size_t cap = 0; ssize_t len; long lno = 0, cnt = 0;
        while ((len = getline(&line, &cap, fp)) >= 0) {
            lno++;
            int m = (regexec(&re, line, 0, NULL, 0) == 0);
            if (invert) m = !m;
            if (m) {
                matched_any = 1;
                cnt++;
                if (!count_only) {
                    if (multi) printf("%s:", argv[i]);
                    if (show_num) printf("%ld:", lno);
                    fwrite(line, 1, (size_t)len, stdout);
                }
            }
        }
        if (count_only) {
            if (multi) printf("%s:", argv[i]);
            printf("%ld\n", cnt);
        }
        free(line);
        if (fp != stdin) fclose(fp);
    }
    regfree(&re);
    return matched_any ? 0 : 1;
}

static void find_walk(const char *path, const char *name_pat) {
    const char *base = strrchr(path, '/');
    base = base ? base + 1 : path;
    if (!name_pat || strstr(base, name_pat) != NULL) printf("%s\n", path);
    struct stat st;
    if (lstat(path, &st) != 0 || !S_ISDIR(st.st_mode)) return;
    DIR *d = opendir(path);
    if (!d) return;
    struct dirent *de;
    while ((de = readdir(d)) != NULL) {
        if (strcmp(de->d_name, ".") == 0 || strcmp(de->d_name, "..") == 0) continue;
        char sub[1024];
        size_t l = strlen(path);
        snprintf(sub, sizeof(sub), "%s%s%s", path, (l > 0 && path[l-1] == '/') ? "" : "/", de->d_name);
        find_walk(sub, name_pat);
    }
    closedir(d);
}

static int cmd_find(int argc, char **argv) {
    const char *root = (argc >= 2 && argv[1][0] != '-') ? argv[1] : ".";
    const char *pat = NULL;
    for (int i = 1; i + 1 < argc; i++) {
        if (strcmp(argv[i], "-name") == 0) { pat = argv[i+1]; break; }
    }
    find_walk(root, pat);
    return 0;
}

static int cmd_which(int argc, char **argv) {
    const char *path = getenv("PATH");
    if (!path) path = "/private/var/darwin/bin:/darwin/bin:/usr/sbin:/usr/bin:/sbin:/bin";
    int rc = 0;
    for (int i = 1; i < argc; i++) {
        bool found = false;
        char *copy = strdup(path);
        for (char *dir = strtok(copy, ":"); dir; dir = strtok(NULL, ":")) {
            char full[1024];
            snprintf(full, sizeof(full), "%s/%s", dir, argv[i]);
            if (access(full, X_OK) == 0) { printf("%s\n", full); found = true; break; }
        }
        free(copy);
        if (!found) rc = 1;
    }
    return rc;
}

static int cmd_uname(int argc, char **argv) {
    struct utsname u;
    if (uname(&u) != 0) return 1;
    if (argc > 1 && strcmp(argv[1], "-a") == 0)
        printf("%s %s %s %s %s\n", u.sysname, u.nodename, u.release, u.version, u.machine);
    else if (argc > 1 && strcmp(argv[1], "-m") == 0) printf("%s\n", u.machine);
    else if (argc > 1 && strcmp(argv[1], "-r") == 0) printf("%s\n", u.release);
    else printf("%s\n", u.sysname);
    return 0;
}

static int cmd_df(int argc, char **argv) {
    const char *targets[] = { "/", "/private/var", NULL };
    printf("%-20s %10s %10s %10s\n", "Path", "Size(MB)", "Used(MB)", "Avail(MB)");
    int i = 0;
    const char *p;
    while ((p = (argc > 1 ? (i + 1 < argc ? argv[i + 1] : NULL) : targets[i])) != NULL) {
        struct statvfs v;
        if (statvfs(p, &v) == 0) {
            unsigned long long tot = (unsigned long long)v.f_blocks * v.f_frsize;
            unsigned long long av  = (unsigned long long)v.f_bavail * v.f_frsize;
            unsigned long long us  = tot - (unsigned long long)v.f_bfree * v.f_frsize;
            printf("%-20s %10llu %10llu %10llu\n", p, tot >> 20, us >> 20, av >> 20);
        }
        i++;
    }
    return 0;
}

static int cmd_stat(int argc, char **argv) {
    int rc = 0;
    for (int i = 1; i < argc; i++) {
        struct stat st;
        if (lstat(argv[i], &st) != 0) { fprintf(stderr, "stat: %s: %s\n", argv[i], strerror(errno)); rc = 1; continue; }
        char mode[11]; fmt_mode(st.st_mode, mode);
        printf("%s: size=%lld mode=%s (0%o) uid=%u gid=%u nlink=%u\n",
               argv[i], (long long)st.st_size, mode, (unsigned)(st.st_mode & 07777),
               (unsigned)st.st_uid, (unsigned)st.st_gid, (unsigned)st.st_nlink);
    }
    return rc;
}

static int cmd_kill(int argc, char **argv) {
    int sig = SIGTERM, i = 1;
    if (i < argc && argv[i][0] == '-') {
        const char *s = argv[i] + 1;
        if (strcmp(s, "KILL") == 0) sig = SIGKILL;
        else if (strcmp(s, "TERM") == 0) sig = SIGTERM;
        else if (strcmp(s, "HUP") == 0) sig = SIGHUP;
        else sig = atoi(s);
        i++;
    }
    int rc = 0;
    for (; i < argc; i++) {
        pid_t pid = (pid_t)atoi(argv[i]);
        if (kill(pid, sig) != 0) { fprintf(stderr, "kill: %d: %s\n", (int)pid, strerror(errno)); rc = 1; }
    }
    return rc;
}

int main(int argc, char **argv) {
    const char *prog = strrchr(argv[0], '/');
    prog = prog ? prog + 1 : argv[0];
    if (strcmp(prog, "dsh-tools") == 0 && argc >= 2) {
        if (strcmp(argv[1], "install-links") == 0) return cmd_install_links(argc >= 3 ? argv[2] : "/private/var/darwin/dsh-tools");
        if (strcmp(argv[1], "--list") == 0) {
            for (int i = 0; APPLETS[i]; i++) printf("%s\n", APPLETS[i]);
            return 0;
        }
        prog = argv[1]; argv++; argc--;
    }
    if (strcmp(prog, "ls") == 0) return cmd_ls(argc, argv);
    if (strcmp(prog, "cat") == 0) return cmd_cat(argc, argv);
    if (strcmp(prog, "cp") == 0) return cmd_cp(argc, argv);
    if (strcmp(prog, "mv") == 0) return cmd_mv(argc, argv);
    if (strcmp(prog, "rm") == 0) return cmd_rm(argc, argv);
    if (strcmp(prog, "mkdir") == 0) return cmd_mkdir(argc, argv);
    if (strcmp(prog, "rmdir") == 0) return cmd_rmdir(argc, argv);
    if (strcmp(prog, "ln") == 0) return cmd_ln(argc, argv);
    if (strcmp(prog, "chmod") == 0) return cmd_chmod(argc, argv);
    if (strcmp(prog, "touch") == 0) return cmd_touch(argc, argv);
    if (strcmp(prog, "head") == 0) return cmd_head(argc, argv);
    if (strcmp(prog, "tail") == 0) return cmd_tail(argc, argv);
    if (strcmp(prog, "wc") == 0) return cmd_wc(argc, argv);
    if (strcmp(prog, "grep") == 0) return cmd_grep(argc, argv);
    if (strcmp(prog, "find") == 0) return cmd_find(argc, argv);
    if (strcmp(prog, "which") == 0) return cmd_which(argc, argv);
    if (strcmp(prog, "uname") == 0) return cmd_uname(argc, argv);
    if (strcmp(prog, "df") == 0) return cmd_df(argc, argv);
    if (strcmp(prog, "stat") == 0) return cmd_stat(argc, argv);
    if (strcmp(prog, "kill") == 0) return cmd_kill(argc, argv);
    if (strcmp(prog, "id") == 0) { printf("uid=%u gid=%u\n", (unsigned)getuid(), (unsigned)getgid()); return 0; }
    if (strcmp(prog, "whoami") == 0) { struct passwd *pw = getpwuid(getuid()); printf("%s\n", pw ? pw->pw_name : "root"); return 0; }
    if (strcmp(prog, "env") == 0) { for (char **e = environ; *e; e++) printf("%s\n", *e); return 0; }
    if (strcmp(prog, "sleep") == 0) { if (argc > 1) sleep((unsigned)atoi(argv[1])); return 0; }
    if (strcmp(prog, "dirname") == 0) { if (argc > 1) printf("%s\n", dirname(argv[1])); return 0; }
    if (strcmp(prog, "basename") == 0) { if (argc > 1) printf("%s\n", basename(argv[1])); return 0; }
    if (strcmp(prog, "readlink") == 0) {
        if (argc < 2) return 1;
        char b[1024]; ssize_t n = readlink(argv[1], b, sizeof(b)-1);
        if (n < 0) return 1; b[n] = '\0'; printf("%s\n", b); return 0;
    }
    if (strcmp(prog, "realpath") == 0) {
        if (argc < 2) return 1;
        char b[PATH_MAX]; if (!realpath(argv[1], b)) return 1; printf("%s\n", b); return 0;
    }
    if (strcmp(prog, "true") == 0) return 0;
    if (strcmp(prog, "false") == 0) return 1;
    if (strcmp(prog, "pwd") == 0) { char b[PATH_MAX]; if (getcwd(b, sizeof(b))) { printf("%s\n", b); return 0; } return 1; }
    if (strcmp(prog, "echo") == 0) { for (int i = 1; i < argc; i++) printf("%s%s", i > 1 ? " " : "", argv[i]); putchar('\n'); return 0; }
    fprintf(stderr, "dsh-tools: unknown applet '%s'\n", prog);
    return 127;
}
