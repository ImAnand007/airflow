/* The executable inside Freefall.app.
 *
 * macOS gives the permissions the agent needs (Accessibility, Input Monitoring, Screen
 * Recording, Microphone, Automation) to an app, and checks who is asking against the
 * signature of the program that is running. The first launcher was a shell script: the
 * program running was then /bin/sh, not Freefall, and Screen Recording stayed refused after the
 * owner had granted it to the app. This program is Freefall's own executable: it starts Python
 * from the runtime as its child and waits for it, so the app stays the one responsible for
 * what Python does.
 *
 * The runtime is in ~/Library/Application Support/Freefall/runtime (tools/packaging/build_app.py).
 */
#include <errno.h>
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

int main(void) {
    const char *home = getenv("HOME");
    if (home == NULL) return 1;
    char runtime[1024], code[1100], python[1100], logs[1024], log[1100];
    snprintf(runtime, sizeof runtime, "%s/Library/Application Support/Freefall/runtime", home);
    snprintf(code, sizeof code, "%s/freefall", runtime);
    snprintf(python, sizeof python, "%s/venv/bin/python", runtime);
    snprintf(logs, sizeof logs, "%s/Library/Logs/Freefall", home);
    snprintf(log, sizeof log, "%s/freefall.log", logs);
    mkdir(logs, 0755);
    setenv("FREEFALL_LOGS", logs, 1);
    setenv("HF_HUB_OFFLINE", "1", 1);          /* the models are on this Mac: starting asks the network for nothing */
    if (chdir(code) != 0) return 1;

    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, log, O_WRONLY | O_CREAT | O_APPEND, 0644);
    posix_spawn_file_actions_adddup2(&actions, STDOUT_FILENO, STDERR_FILENO);
    char *argv[] = {python, "-m", "desktop.application.menubar", NULL};
    pid_t pid;
    int err = posix_spawn(&pid, python, &actions, NULL, argv, environ);
    posix_spawn_file_actions_destroy(&actions);
    if (err != 0) return 1;
    int status = 0;
    while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
