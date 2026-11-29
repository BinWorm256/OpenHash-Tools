#define _POSIX_C_SOURCE 200809L

#include <ctype.h>
#include <errno.h>
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <gdk/gdk.h>
#include <gdk/gdkkeysyms.h>
#include <gio/gio.h>
#include <glib.h>
#include <gtk/gtk.h>
#include <pwd.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#define TINT2_MARGIN 39
#define FOCUS_GRACE_SECONDS 0.25

static const char *CSS_DATA =
    "window {\n"
    "    background-color: transparent;\n"
    "}\n"
    "#main-container {\n"
    "    background-color: #242629;\n"
    "    border: 1px solid #3a3d42;\n"
    "    border-radius: 14px;\n"
    "    padding: 14px;\n"
    "    color: #e4e6eb;\n"
    "}\n"
    "#user-header {\n"
    "    padding-bottom: 2px;\n"
    "}\n"
    "#user-name {\n"
    "    font-size: 14px;\n"
    "    font-weight: bold;\n"
    "    color: #e4e6eb;\n"
    "}\n"
    "entry {\n"
    "    background-color: #1b1c1f;\n"
    "    color: #e4e6eb;\n"
    "    border: 1px solid #3a3d42;\n"
    "    border-radius: 7px;\n"
    "    padding: 5px 10px;\n"
    "    font-size: 12px;\n"
    "    min-height: 26px;\n"
    "    caret-color: #9aa5b1;\n"
    "}\n"
    "entry:focus {\n"
    "    border-color: #7b8794;\n"
    "}\n"
    "list {\n"
    "    background-color: transparent;\n"
    "}\n"
    "row {\n"
    "    border-radius: 8px;\n"
    "    padding: 4px 6px;\n"
    "    margin: 2px 0;\n"
    "    transition: background-color 120ms ease;\n"
    "}\n"
    "row:hover {\n"
    "    background-color: #32353a;\n"
    "}\n"
    "row:selected {\n"
    "    background-color: #42464d;\n"
    "}\n"
    "#app-title {\n"
    "    font-size: 13px;\n"
    "    font-weight: bold;\n"
    "    color: #e4e6eb;\n"
    "}\n"
    "#app-desc {\n"
    "    font-size: 11px;\n"
    "    color: #a0a6b0;\n"
    "}\n"
    "#footer-bar {\n"
    "    border-top: 1px solid #3a3d42;\n"
    "    padding-top: 8px;\n"
    "    margin-top: 4px;\n"
    "}\n"
    "#quick-btn {\n"
    "    background-color: #1b1c1f;\n"
    "    border: 1px solid #3a3d42;\n"
    "    border-radius: 8px;\n"
    "    padding: 6px 10px;\n"
    "    color: #b0b6c0;\n"
    "}\n"
    "#quick-btn:hover {\n"
    "    background-color: #32353a;\n"
    "    color: #e4e6eb;\n"
    "    border-color: #525760;\n"
    "}\n"
    "#power-btn {\n"
    "    background-color: #151618;\n"
    "    border: 1px solid #2d3035;\n"
    "    border-radius: 8px;\n"
    "    padding: 6px 10px;\n"
    "    color: #9aa0aa;\n"
    "}\n"
    "#power-btn:hover {\n"
    "    background-color: #2d3035;\n"
    "    color: #f08a8a;\n"
    "    border-color: #4b5058;\n"
    "}\n"
    "scrollbar slider {\n"
    "    min-width: 4px;\n"
    "    border-radius: 4px;\n"
    "    background-color: #4a4e57;\n"
    "}\n";

typedef struct {
    GtkWidget *window;
    GtkWidget *search_entry;
    GtkWidget *scrolled;
    GtkWidget *listbox;

    GPtrArray *all_rows;
    GPtrArray *visible_rows;
    char *query;
    char *pid_path;

    gint64 opened_at_us;
    bool closing;
    bool pid_written;
} LenapApp;

typedef struct {
    GAppInfo *app_info;
    char *search_blob;
} RowData;

typedef struct {
    LenapApp *app;
    const char *const *argv;
} CommandAction;

static char *get_current_username(void) {
    const char *env_user = g_get_user_name();
    if (env_user && *env_user) {
        return g_strdup(env_user);
    }
    struct passwd *pw = getpwuid(geteuid());
    if (pw && pw->pw_name && *pw->pw_name) {
        return g_strdup(pw->pw_name);
    }
    return g_strdup("user");
}

static char *build_pid_path(void) {
    char *user = get_current_username();
    char *path = g_strdup_printf("/tmp/lenap-%s.pid", user);
    g_free(user);
    return path;
}

static char *capitalize_first(const char *s) {
    if (!s || !*s) {
        return g_strdup("");
    }
    char *copy = g_strdup(s);
    copy[0] = (char)g_ascii_toupper((guchar)copy[0]);
    return copy;
}

static void remove_pid(LenapApp *app, bool force) {
    if (!app || !app->pid_path) {
        return;
    }
    if (force) {
        unlink(app->pid_path);
        app->pid_written = false;
        return;
    }
    if (!app->pid_written) {
        return;
    }

    char *contents = NULL;
    if (g_file_get_contents(app->pid_path, &contents, NULL, NULL)) {
        long stored_pid = strtol(g_strstrip(contents), NULL, 10);
        g_free(contents);
        if (stored_pid == (long)getpid()) {
            unlink(app->pid_path);
        }
    }
    app->pid_written = false;
}

static bool write_pid(LenapApp *app) {
    if (!app || !app->pid_path) {
        return false;
    }
    char *buf = g_strdup_printf("%ld\n", (long)getpid());
    GError *err = NULL;
    bool ok = g_file_set_contents(app->pid_path, buf, -1, &err);
    g_free(buf);
    if (!ok) {
        g_printerr("Failed to write PID file %s: %s\n",
                   app->pid_path, err ? err->message : "unknown error");
        g_clear_error(&err);
        return false;
    }
    app->pid_written = true;
    return true;
}

static bool is_pid_running(long pid) {
    if (pid <= 0 || pid == (long)getpid()) {
        return false;
    }
    char proc_path[64];
    snprintf(proc_path, sizeof(proc_path), "/proc/%ld", pid);
    if (access(proc_path, F_OK) != 0) {
        return false;
    }
    if (kill((pid_t)pid, 0) == 0) {
        return true;
    }
    return errno == EPERM;
}

static bool toggle_existing_instance(LenapApp *app) {
    if (!app || !app->pid_path || access(app->pid_path, F_OK) != 0) {
        return false;
    }

    char *contents = NULL;
    if (!g_file_get_contents(app->pid_path, &contents, NULL, NULL)) {
        remove_pid(app, true);
        return false;
    }

    char *trimmed = g_strstrip(contents);
    char *endptr = NULL;
    errno = 0;
    long pid = strtol(trimmed, &endptr, 10);
    if (errno != 0 || endptr == trimmed || pid <= 0) {
        g_free(contents);
        remove_pid(app, true);
        return false;
    }
    g_free(contents);

    if (is_pid_running(pid)) {
        if (kill((pid_t)pid, SIGTERM) == 0) {
            for (int i = 0; i < 20; i++) {
                if (!is_pid_running(pid)) {
                    break;
                }
                g_usleep(20000);
            }
            return true;
        }
        return false;
    }

    remove_pid(app, true);
    return false;
}

static void close_menu(LenapApp *app) {
    if (!app || app->closing) {
        return;
    }
    app->closing = true;
    remove_pid(app, false);
    if (app->window && GTK_IS_WIDGET(app->window)) {
        gtk_widget_destroy(app->window);
        app->window = NULL;
    }
}

static void launch_app_info(LenapApp *app, GAppInfo *app_info) {
    if (!app_info) {
        close_menu(app);
        return;
    }

    GdkDisplay *display = gdk_display_get_default();
    GdkAppLaunchContext *ctx = display ? gdk_display_get_app_launch_context(display) : NULL;

    GError *err = NULL;
    if (!g_app_info_launch(app_info, NULL, G_APP_LAUNCH_CONTEXT(ctx), &err)) {
        g_printerr("Failed to launch application: %s\n",
                   err ? err->message : "unknown error");
        g_clear_error(&err);
    }

    if (ctx) {
        g_object_unref(ctx);
    }
    close_menu(app);
}

static void spawn_detached_argv(const char *const *argv) {
    if (!argv || !argv[0]) {
        return;
    }
    GError *err = NULL;
    if (!g_spawn_async(NULL, (char **)argv, NULL,
                       G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD,
                       NULL, NULL, NULL, &err)) {
        g_printerr("Failed to run %s: %s\n",
                   argv[0], err ? err->message : "unknown error");
        g_clear_error(&err);
    }
}

static void on_command_action_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    CommandAction *action = user_data;
    if (!action) {
        return;
    }
    LenapApp *app = action->app;
    const char *const *argv = action->argv;
    close_menu(app);
    spawn_detached_argv(argv);
}

static void scroll_to_row(LenapApp *app, GtkListBoxRow *row) {
    if (!app || !app->scrolled || !row) {
        return;
    }
    GtkAdjustment *adj = gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(app->scrolled));
    if (!adj) {
        return;
    }

    GtkAllocation alloc;
    gtk_widget_get_allocation(GTK_WIDGET(row), &alloc);
    if (alloc.height <= 0) {
        return;
    }

    double top = (double)alloc.y;
    double bottom = (double)(alloc.y + alloc.height);
    double val = gtk_adjustment_get_value(adj);
    double page = gtk_adjustment_get_page_size(adj);

    if (top < val) {
        gtk_adjustment_set_value(adj, top);
    } else if (bottom > val + page) {
        gtk_adjustment_set_value(adj, bottom - page);
    }
}

static void rebuild_visible_rows(LenapApp *app) {
    g_ptr_array_set_size(app->visible_rows, 0);

    bool has_query = (app->query && app->query[0] != '\0');
    for (guint i = 0; i < app->all_rows->len; i++) {
        GtkListBoxRow *row = g_ptr_array_index(app->all_rows, i);
        RowData *data = g_object_get_data(G_OBJECT(row), "lenap-row-data");
        bool match = true;
        if (has_query) {
            match = (data && data->search_blob && strstr(data->search_blob, app->query) != NULL);
        }
        if (match) {
            g_ptr_array_add(app->visible_rows, row);
        }
    }

    GtkListBoxRow *first = (app->visible_rows->len > 0)
                              ? g_ptr_array_index(app->visible_rows, 0)
                              : NULL;
    gtk_list_box_select_row(GTK_LIST_BOX(app->listbox), first);
    if (first != NULL) {
        scroll_to_row(app, first);
    }
}

static gboolean filter_app_row_cb(GtkListBoxRow *row, gpointer user_data) {
    LenapApp *app = user_data;
    if (!app || !app->query || app->query[0] == '\0') {
        return TRUE;
    }
    RowData *data = g_object_get_data(G_OBJECT(row), "lenap-row-data");
    if (!data || !data->search_blob) {
        return FALSE;
    }
    return strstr(data->search_blob, app->query) != NULL ? TRUE : FALSE;
}

static void on_search_changed_cb(GtkSearchEntry *entry, gpointer user_data) {
    LenapApp *app = user_data;
    const char *raw = gtk_entry_get_text(GTK_ENTRY(entry));
    char *trimmed = g_strdup(raw ? raw : "");
    g_strstrip(trimmed);
    char *lower = g_utf8_strdown(trimmed, -1);
    g_free(trimmed);

    g_free(app->query);
    app->query = lower;

    gtk_list_box_invalidate_filter(GTK_LIST_BOX(app->listbox));
    rebuild_visible_rows(app);
}

static void move_selection(LenapApp *app, int delta) {
    if (!app || app->visible_rows->len == 0) {
        return;
    }

    GtkListBoxRow *current = gtk_list_box_get_selected_row(GTK_LIST_BOX(app->listbox));
    int n = (int)app->visible_rows->len;
    int idx = 0;
    bool found = false;

    if (current) {
        for (int i = 0; i < n; i++) {
            if (g_ptr_array_index(app->visible_rows, (guint)i) == current) {
                idx = i;
                found = true;
                break;
            }
        }
    }

    if (found) {
        idx = ((idx + delta) % n + n) % n;
    } else {
        idx = (delta > 0) ? 0 : (n - 1);
    }

    GtkListBoxRow *target = g_ptr_array_index(app->visible_rows, (guint)idx);
    gtk_list_box_select_row(GTK_LIST_BOX(app->listbox), target);
    scroll_to_row(app, target);
}

static void activate_selected_row(LenapApp *app) {
    if (!app || app->visible_rows->len == 0) {
        return;
    }
    GtkListBoxRow *selected = gtk_list_box_get_selected_row(GTK_LIST_BOX(app->listbox));
    if (!selected) {
        return;
    }

    bool in_visible = false;
    for (guint i = 0; i < app->visible_rows->len; i++) {
        if (g_ptr_array_index(app->visible_rows, i) == selected) {
            in_visible = true;
            break;
        }
    }

    if (!in_visible) {
        return;
    }

    RowData *data = g_object_get_data(G_OBJECT(selected), "lenap-row-data");
    if (data && data->app_info) {
        launch_app_info(app, data->app_info);
    }
}

static void on_search_activate_cb(GtkEntry *entry, gpointer user_data) {
    (void)entry;
    activate_selected_row((LenapApp *)user_data);
}

static void on_row_activated_cb(GtkListBox *box, GtkListBoxRow *row, gpointer user_data) {
    (void)box;
    LenapApp *app = user_data;
    if (!row) {
        return;
    }
    RowData *data = g_object_get_data(G_OBJECT(row), "lenap-row-data");
    if (data && data->app_info) {
        launch_app_info(app, data->app_info);
    }
}

static gboolean on_focus_out_cb(GtkWidget *widget, GdkEventFocus *event, gpointer user_data) {
    (void)widget;
    (void)event;
    LenapApp *app = user_data;
    gint64 now_us = g_get_monotonic_time();
    double elapsed = (double)(now_us - app->opened_at_us) / 1000000.0;
    if (elapsed < FOCUS_GRACE_SECONDS) {
        return FALSE;
    }
    close_menu(app);
    return FALSE;
}

static gboolean on_key_press_cb(GtkWidget *widget, GdkEventKey *event, gpointer user_data) {
    (void)widget;
    LenapApp *app = user_data;
    switch (event->keyval) {
        case GDK_KEY_Escape:
            close_menu(app);
            return TRUE;
        case GDK_KEY_Down:
            move_selection(app, 1);
            return TRUE;
        case GDK_KEY_Up:
            move_selection(app, -1);
            return TRUE;
        case GDK_KEY_Return:
        case GDK_KEY_KP_Enter:
            activate_selected_row(app);
            return TRUE;
        default:
            return FALSE;
    }
}

static void on_destroy_cb(GtkWidget *widget, gpointer user_data) {
    (void)widget;
    LenapApp *app = user_data;
    remove_pid(app, false);
    gtk_main_quit();
}

typedef struct {
    char *sort_key;
    GAppInfo *app_info;
    char *name;
    char *desc;
    char *search_blob;
} AppEntry;

static void app_entry_free(gpointer ptr) {
    AppEntry *e = ptr;
    if (!e) {
        return;
    }
    g_free(e->sort_key);
    g_clear_object(&e->app_info);
    g_free(e->name);
    g_free(e->desc);
    g_free(e->search_blob);
    g_free(e);
}

static int compare_app_entries(gconstpointer a, gconstpointer b) {
    const AppEntry *ea = *(const AppEntry *const *)a;
    const AppEntry *eb = *(const AppEntry *const *)b;
    return g_strcmp0(ea->sort_key ? ea->sort_key : "",
                     eb->sort_key ? eb->sort_key : "");
}

static void row_data_free(gpointer ptr) {
    RowData *d = ptr;
    if (!d) {
        return;
    }
    g_clear_object(&d->app_info);
    g_free(d->search_blob);
    g_free(d);
}

static void populate_apps(LenapApp *app) {
    GList *all = g_app_info_get_all();
    GPtrArray *entries = g_ptr_array_new_with_free_func(app_entry_free);

    for (GList *l = all; l != NULL; l = l->next) {
        GAppInfo *info = G_APP_INFO(l->data);
        if (!g_app_info_should_show(info)) {
            continue;
        }

        const char *disp = g_app_info_get_display_name(info);
        const char *raw_name = (disp && *disp) ? disp : g_app_info_get_name(info);
        const char *name = (raw_name && *raw_name) ? raw_name : "";

        const char *raw_desc = g_app_info_get_description(info);
        const char *desc = (raw_desc && *raw_desc) ? raw_desc : "System application";

        const char *cmd = g_app_info_get_commandline(info);
        const char *exec_str = cmd ? cmd : "";

        char *name_lower = g_utf8_strdown(name, -1);
        char *desc_lower = g_utf8_strdown(desc, -1);
        char *exec_lower = g_utf8_strdown(exec_str, -1);

        AppEntry *entry = g_new0(AppEntry, 1);
        entry->sort_key = g_strdup(name_lower);
        entry->app_info = G_APP_INFO(g_object_ref(info));
        entry->name = g_strdup(name);
        entry->desc = g_strdup(desc);
        entry->search_blob = g_strdup_printf("%s %s %s", name_lower, desc_lower, exec_lower);

        g_free(name_lower);
        g_free(desc_lower);
        g_free(exec_lower);

        g_ptr_array_add(entries, entry);
    }

    g_list_free_full(all, g_object_unref);
    g_ptr_array_sort(entries, compare_app_entries);

    for (guint i = 0; i < entries->len; i++) {
        AppEntry *entry = g_ptr_array_index(entries, i);

        GtkWidget *row = gtk_list_box_row_new();
        RowData *rdata = g_new0(RowData, 1);
        rdata->app_info = G_APP_INFO(g_object_ref(entry->app_info));
        rdata->search_blob = g_strdup(entry->search_blob);
        g_object_set_data_full(G_OBJECT(row), "lenap-row-data", rdata, row_data_free);

        GtkWidget *hbox = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        gtk_container_set_border_width(GTK_CONTAINER(hbox), 4);

        GIcon *gicon = g_app_info_get_icon(entry->app_info);
        GtkWidget *image = NULL;
        if (gicon != NULL) {
            image = gtk_image_new_from_gicon(gicon, GTK_ICON_SIZE_DND);
        } else {
            image = gtk_image_new_from_icon_name("application-x-executable", GTK_ICON_SIZE_DND);
        }
        gtk_image_set_pixel_size(GTK_IMAGE(image), 32);

        GtkWidget *vbox = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
        gtk_widget_set_valign(vbox, GTK_ALIGN_CENTER);

        GtkWidget *title_label = gtk_label_new(entry->name);
        gtk_widget_set_name(title_label, "app-title");
        gtk_label_set_xalign(GTK_LABEL(title_label), 0.0f);
        gtk_label_set_ellipsize(GTK_LABEL(title_label), PANGO_ELLIPSIZE_END);

        GtkWidget *desc_label = gtk_label_new(entry->desc);
        gtk_widget_set_name(desc_label, "app-desc");
        gtk_label_set_xalign(GTK_LABEL(desc_label), 0.0f);
        gtk_label_set_ellipsize(GTK_LABEL(desc_label), PANGO_ELLIPSIZE_END);

        gtk_box_pack_start(GTK_BOX(vbox), title_label, FALSE, FALSE, 0);
        gtk_box_pack_start(GTK_BOX(vbox), desc_label, FALSE, FALSE, 0);

        gtk_box_pack_start(GTK_BOX(hbox), image, FALSE, FALSE, 0);
        gtk_box_pack_start(GTK_BOX(hbox), vbox, TRUE, TRUE, 0);
        gtk_container_add(GTK_CONTAINER(row), hbox);

        gtk_container_add(GTK_CONTAINER(app->listbox), row);
        g_ptr_array_add(app->all_rows, row);
        g_ptr_array_add(app->visible_rows, row);
    }

    g_ptr_array_free(entries, TRUE);
}

static GtkWidget *build_header(void) {
    GtkWidget *header_box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_widget_set_name(header_box, "user-header");
    gtk_widget_set_valign(header_box, GTK_ALIGN_CENTER);

    GtkWidget *avatar = NULL;
    const char *home = g_get_home_dir();
    if (home && *home) {
        char *face_path = g_build_filename(home, ".face", NULL);
        if (g_file_test(face_path, G_FILE_TEST_IS_REGULAR)) {
            GError *err = NULL;
            GdkPixbuf *pixbuf = gdk_pixbuf_new_from_file_at_scale(face_path, 30, 30, TRUE, &err);
            if (pixbuf) {
                avatar = gtk_image_new_from_pixbuf(pixbuf);
                g_object_unref(pixbuf);
            } else {
                g_clear_error(&err);
            }
        }
        g_free(face_path);
    }

    if (!avatar) {
        avatar = gtk_image_new_from_icon_name("avatar-default-symbolic", GTK_ICON_SIZE_DND);
        gtk_image_set_pixel_size(GTK_IMAGE(avatar), 30);
    }

    char *user_raw = get_current_username();
    char *user_cap = capitalize_first(user_raw);
    GtkWidget *user_label = gtk_label_new(user_cap);
    gtk_widget_set_name(user_label, "user-name");
    gtk_label_set_xalign(GTK_LABEL(user_label), 0.0f);
    gtk_widget_set_valign(user_label, GTK_ALIGN_CENTER);
    g_free(user_cap);
    g_free(user_raw);

    gtk_box_pack_start(GTK_BOX(header_box), avatar, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(header_box), user_label, TRUE, TRUE, 0);
    return header_box;
}

static char *detect_lock_command(void) {
    static const char *const lockers[] = {
        "slock", "i3lock", "betterlockscreen", "xflock4", NULL
    };
    for (int i = 0; lockers[i] != NULL; i++) {
        char *found = g_find_program_in_path(lockers[i]);
        if (found) {
            return found;
        }
    }
    return NULL;
}

static GtkWidget *make_action_button(LenapApp *app, const char *style_name,
                                     const char *icon_name, const char *tooltip,
                                     const char *const *argv) {
    GtkWidget *btn = gtk_button_new();
    gtk_widget_set_name(btn, style_name);
    gtk_widget_set_tooltip_text(btn, tooltip);
    gtk_widget_set_can_focus(btn, FALSE);

    GtkWidget *icon = gtk_image_new_from_icon_name(icon_name, GTK_ICON_SIZE_MENU);
    gtk_container_add(GTK_CONTAINER(btn), icon);

    CommandAction *act = g_new0(CommandAction, 1);
    act->app = app;
    act->argv = argv;
    g_signal_connect_data(btn, "clicked",
                          G_CALLBACK(on_command_action_clicked), act,
                          (GClosureNotify)g_free, 0);
    return btn;
}

static GtkWidget *build_footer(LenapApp *app) {
    GtkWidget *footer_box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_widget_set_name(footer_box, "footer-bar");

    static const char *const lxappearance_cmd[] = {"lxappearance", NULL};
    GtkWidget *appear_btn = make_action_button(
        app, "quick-btn", "preferences-desktop-theme-symbolic",
        "Customize Look and Feel (lxappearance)", lxappearance_cmd
    );
    gtk_box_pack_start(GTK_BOX(footer_box), appear_btn, FALSE, FALSE, 0);

    GtkWidget *spacer = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_box_pack_start(GTK_BOX(footer_box), spacer, TRUE, TRUE, 0);

    char *lock_bin = detect_lock_command();
    if (lock_bin) {
        static const char *lock_argv[3];
        if (g_str_has_suffix(lock_bin, "/betterlockscreen") || strcmp(lock_bin, "betterlockscreen") == 0) {
            lock_argv[0] = lock_bin;
            lock_argv[1] = "-l";
            lock_argv[2] = NULL;
        } else {
            lock_argv[0] = lock_bin;
            lock_argv[1] = NULL;
        }
        GtkWidget *lock_btn = make_action_button(
            app, "power-btn", "system-lock-screen-symbolic",
            "Lock Screen", lock_argv
        );
        gtk_box_pack_start(GTK_BOX(footer_box), lock_btn, FALSE, FALSE, 0);
    }

    static const char *const logout_cmd[] = {
        "sh", "-c", "pkill -u \"$USER\" -x tint2 spacefm; openbox --exit", NULL
    };
    static const char *const reboot_cmd[] = {"loginctl", "reboot", NULL};
    static const char *const poweroff_cmd[] = {"loginctl", "poweroff", NULL};

    gtk_box_pack_start(GTK_BOX(footer_box),
                       make_action_button(app, "power-btn", "system-log-out-symbolic",
                                          "Log Out", logout_cmd),
                       FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(footer_box),
                       make_action_button(app, "power-btn", "system-reboot-symbolic",
                                          "Reboot", reboot_cmd),
                       FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(footer_box),
                       make_action_button(app, "power-btn", "system-shutdown-symbolic",
                                          "Power Off", poweroff_cmd),
                       FALSE, FALSE, 0);

    return footer_box;
}

static void setup_rgba(GtkWidget *window) {
    GdkScreen *screen = gtk_widget_get_screen(window);
    if (screen != NULL) {
        GdkVisual *visual = gdk_screen_get_rgba_visual(screen);
        if (visual != NULL && gdk_screen_is_composited(screen)) {
            gtk_widget_set_visual(window, visual);
        }
    }
    gtk_widget_set_app_paintable(window, TRUE);
}

static void apply_css(void) {
    GdkScreen *screen = gdk_screen_get_default();
    if (!screen) {
        return;
    }
    GtkCssProvider *provider = gtk_css_provider_new();
    GError *err = NULL;
    if (gtk_css_provider_load_from_data(provider, CSS_DATA, -1, &err)) {
        gtk_style_context_add_provider_for_screen(
            screen, GTK_STYLE_PROVIDER(provider), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION
        );
    } else {
        g_printerr("Failed to parse CSS: %s\n", err ? err->message : "unknown error");
        g_clear_error(&err);
    }
    g_object_unref(provider);
}

static void position_bottom_left(LenapApp *app) {
    GdkDisplay *display = gdk_display_get_default();
    if (!display || !app || !app->window) {
        return;
    }

    GdkMonitor *monitor = gdk_display_get_primary_monitor(display);
    if (!monitor && gdk_display_get_n_monitors(display) > 0) {
        monitor = gdk_display_get_monitor(display, 0);
    }
    if (!monitor) {
        return;
    }

    GdkRectangle geom;
    gdk_monitor_get_geometry(monitor, &geom);

    int win_width = 0;
    int win_height = 0;
    gtk_window_get_size(GTK_WINDOW(app->window), &win_width, &win_height);

    int x = geom.x + 8;
    int y = geom.y + geom.height - win_height - TINT2_MARGIN;
    gtk_window_move(GTK_WINDOW(app->window), x, y);
}

static LenapApp *g_signal_app = NULL;

static void handle_signal(int signum) {
    (void)signum;
    if (g_signal_app) {
        remove_pid(g_signal_app, false);
    }
    gtk_main_quit();
}

int main(int argc, char **argv) {
    const char *display_env = g_getenv("DISPLAY");
    if (!display_env || !*display_env) {
        g_printerr("Error: DISPLAY is not set. Run lenap inside an X11 session.\n");
        return 1;
    }

    gtk_init(&argc, &argv);

    LenapApp app;
    memset(&app, 0, sizeof(app));
    app.all_rows = g_ptr_array_new();
    app.visible_rows = g_ptr_array_new();
    app.query = g_strdup("");
    app.pid_path = build_pid_path();
    app.opened_at_us = g_get_monotonic_time();

    if (toggle_existing_instance(&app)) {
        g_free(app.query);
        g_free(app.pid_path);
        g_ptr_array_free(app.all_rows, TRUE);
        g_ptr_array_free(app.visible_rows, TRUE);
        return 0;
    }

    if (!write_pid(&app)) {
        g_free(app.query);
        g_free(app.pid_path);
        g_ptr_array_free(app.all_rows, TRUE);
        g_ptr_array_free(app.visible_rows, TRUE);
        return 1;
    }

    g_signal_app = &app;
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = handle_signal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);

    app.window = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_window_set_title(GTK_WINDOW(app.window), "lenap");
    gtk_window_set_decorated(GTK_WINDOW(app.window), FALSE);
    gtk_window_set_skip_taskbar_hint(GTK_WINDOW(app.window), TRUE);
    gtk_window_set_skip_pager_hint(GTK_WINDOW(app.window), TRUE);
    gtk_window_set_keep_above(GTK_WINDOW(app.window), TRUE);
    gtk_window_set_resizable(GTK_WINDOW(app.window), FALSE);
    gtk_window_set_default_size(GTK_WINDOW(app.window), 430, 560);

    setup_rgba(app.window);
    apply_css();

    g_signal_connect(app.window, "focus-out-event", G_CALLBACK(on_focus_out_cb), &app);
    g_signal_connect(app.window, "key-press-event", G_CALLBACK(on_key_press_cb), &app);
    g_signal_connect(app.window, "destroy", G_CALLBACK(on_destroy_cb), &app);

    GtkWidget *outer_box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_name(outer_box, "main-container");
    gtk_container_add(GTK_CONTAINER(app.window), outer_box);

    gtk_box_pack_start(GTK_BOX(outer_box), build_header(), FALSE, FALSE, 0);

    app.search_entry = gtk_search_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(app.search_entry), "Search applications...");
    g_signal_connect(app.search_entry, "search-changed", G_CALLBACK(on_search_changed_cb), &app);
    g_signal_connect(app.search_entry, "activate", G_CALLBACK(on_search_activate_cb), &app);
    gtk_box_pack_start(GTK_BOX(outer_box), app.search_entry, FALSE, FALSE, 0);

    app.scrolled = gtk_scrolled_window_new(NULL, NULL);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(app.scrolled),
                                   GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_vexpand(app.scrolled, TRUE);
    gtk_box_pack_start(GTK_BOX(outer_box), app.scrolled, TRUE, TRUE, 0);

    app.listbox = gtk_list_box_new();
    gtk_list_box_set_selection_mode(GTK_LIST_BOX(app.listbox), GTK_SELECTION_SINGLE);
    gtk_list_box_set_filter_func(GTK_LIST_BOX(app.listbox), filter_app_row_cb, &app, NULL);
    g_signal_connect(app.listbox, "row-activated", G_CALLBACK(on_row_activated_cb), &app);
    gtk_container_add(GTK_CONTAINER(app.scrolled), app.listbox);

    gtk_box_pack_start(GTK_BOX(outer_box), build_footer(&app), FALSE, FALSE, 0);

    populate_apps(&app);
    gtk_widget_show_all(app.window);
    position_bottom_left(&app);
    gtk_window_present_with_time(GTK_WINDOW(app.window), GDK_CURRENT_TIME);
    gtk_widget_grab_focus(app.search_entry);

    if (app.visible_rows->len > 0) {
        gtk_list_box_select_row(GTK_LIST_BOX(app.listbox),
                                g_ptr_array_index(app.visible_rows, 0));
    }

    gtk_main();

    remove_pid(&app, false);
    g_free(app.query);
    g_free(app.pid_path);
    g_ptr_array_free(app.all_rows, TRUE);
    g_ptr_array_free(app.visible_rows, TRUE);
    return 0;
}
