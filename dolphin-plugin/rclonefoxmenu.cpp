// SPDX-License-Identifier: GPL-3.0-or-later
// The rclonefox submenu in Dolphin's right-click menu.
// It only appears when every selected item is inside an rclone mount known to rclonefox.

#include <KAbstractFileItemActionPlugin>
#include <KFileItemListProperties>
#include <KPluginFactory>

#include <QAction>
#include <QDir>
#include <QFile>
#include <QHash>
#include <QIcon>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMenu>
#include <QProcess>
#include <QStandardPaths>

class RclonefoxMenu : public KAbstractFileItemActionPlugin
{
    Q_OBJECT

public:
    explicit RclonefoxMenu(QObject *parent, const QVariantList & = {})
        : KAbstractFileItemActionPlugin(parent)
    {
    }

    QList<QAction *> actions(const KFileItemListProperties &props, QWidget *parent) override
    {
        QString single; // root of the mount, when one item is selected
        const QStringList roots = mountRoots();
        if (roots.isEmpty() || props.urlList().isEmpty()) {
            return {};
        }
        QStringList paths;
        bool waiting = !m_live; // something under the selection waits to upload (unknown: say yes)
        const QList<QUrl> urls = props.urlList();
        for (const QUrl &url : urls) {
            if (!url.isLocalFile()) {
                return {};
            }
            const QString path = QDir::cleanPath(url.toLocalFile());
            QString found; // the innermost mount, as the rclonefox command picks it
            for (const QString &root : roots) {
                if ((path == root || path.startsWith(root + QLatin1Char('/'))) && root.size() > found.size()) {
                    found = root;
                }
            }
            single = found;
            if (found.isEmpty()) {
                return {};
            }
            const QString rel = path == found ? QString() : path.mid(found.size() + 1);
            for (const QString &q : m_queued.value(found)) {
                if (rel.isEmpty() || q == rel || q.startsWith(rel + QLatin1Char('/'))) {
                    waiting = true;
                    break;
                }
            }
            paths.append(path);
        }

        QString program = QStandardPaths::findExecutable(QStringLiteral("rclonefox"));
        if (program.isEmpty()) {
            program = QDir::homePath() + QStringLiteral("/.local/bin/rclonefox");
        }
        QIcon icon = QIcon::fromTheme(QStringLiteral("rclonefox"));
        if (icon.isNull()) {
            icon = QIcon(QStandardPaths::locate(QStandardPaths::GenericDataLocation,
                                                QStringLiteral("icons/hicolor/scalable/apps/rclonefox.svg")));
        }

        auto *menu = new QMenu(parent);
        struct Entry {
            const char *action;
            const char *label;
            const char *icon;
        };
        static const Entry entries[] = {
            {"refresh", "Refresh folder", "view-refresh"},
            {nullptr, nullptr, nullptr},
            {"keep", "Always keep on this device", "cloud-download"},
            {"free", "Free up space", "edit-clear-all"},
            {nullptr, nullptr, nullptr},
            {"first", "Upload first", "go-top"},
            {"back", "Upload last", "go-bottom"},
            {"hold", "Hold upload", "media-playback-pause"},
            {"release", "Release upload", "media-playback-start"},
            {nullptr, nullptr, nullptr},
            {"always-first", "Always upload this first", "favorite"},
            {"always-hold", "Always hold this", "dialog-cancel"},
            {"forget", "Forget rule for this", "edit-clear"},
        };
        for (const Entry &e : entries) {
            if (!e.action) {
                menu->addSeparator();
                continue;
            }
            QAction *act = menu->addAction(QIcon::fromTheme(QLatin1String(e.icon)), label(e.action, QString::fromUtf8(e.label)));
            // the queue entries act only on files waiting to upload: greyed out when there are none
            if (!waiting && isQueueAction(e.action)) {
                act->setEnabled(false);
            }
            const QStringList args = QStringList{QString::fromLatin1(e.action)} + paths;
            connect(act, &QAction::triggered, this, [program, args]() {
                QProcess::startDetached(program, args);
            });
        }
        // What the storage service offers for one item (open on its website, links, share options),
        // as rclonefox lists it for each mount: [[action, menu text], ...].
        if (paths.size() == 1 && !m_actions.value(single).isEmpty()) {
            const QString service = m_services.value(single);
            if (service.isEmpty()) {
                menu->addSeparator();
            } else {
                menu->addSection(service);
            }
            const QJsonArray entries = m_actions.value(single);
            for (const QJsonValue &v : entries) {
                const QJsonArray pair = v.toArray();
                const QString action = pair.at(0).toString();
                const QString text = pair.at(1).toString();
                if (!m_known.contains(action) || text.isEmpty()) {
                    continue; // only actions this plugin knows: the state file is not a list of commands
                }
                QAction *act = menu->addAction(QIcon::fromTheme(m_known.value(action)), text);
                const QStringList args{action, QStringLiteral("--"), paths.first()};
                connect(act, &QAction::triggered, this, [program, args]() {
                    QProcess::startDetached(program, args);
                });
            }
        }
        auto *top = new QAction(icon, QStringLiteral("rclonefox"), parent);
        top->setMenu(menu);
        return {top};
    }

private:
    QHash<QString, QJsonArray> m_actions; // mount root -> what its service offers for one item
    QHash<QString, QStringList> m_queued; // mount root -> files waiting to upload, relative to it
    bool m_live = false;                  // rclonefox is running, so m_queued is current

    static bool isQueueAction(const char *action)
    {
        const QByteArray a(action);
        return a == "first" || a == "back" || a == "hold" || a == "release";
    }

    static bool sameProcess(qint64 pid, qint64 start)
    {
        QFile f(QStringLiteral("/proc/%1/stat").arg(pid));
        if (pid <= 0 || !f.open(QIODevice::ReadOnly)) {
            return false;
        }
        if (start <= 0) {
            return true; // state file from an older rclonefox, which did not record it
        }
        const QByteArray stat = f.readAll();
        const QList<QByteArray> fields = stat.mid(stat.lastIndexOf(')') + 2).split(' ');
        return fields.size() > 19 && fields.at(19).toLongLong() == start;
    }
    QHash<QString, QString> m_services;   // mount root -> name of its service
    const QHash<QString, QString> m_known{{QStringLiteral("open-online"), QStringLiteral("internet-web-browser")},
                                          {QStringLiteral("copy-link"), QStringLiteral("edit-copy")},
                                          {QStringLiteral("share"), QStringLiteral("document-share")},
                                          {QStringLiteral("share-options"), QStringLiteral("configure")}};
    QJsonObject m_labels;      // menu texts in the language rclonefox runs in (empty: English)

    QString label(const char *action, const QString &english) const
    {
        const QString text = m_labels.value(QLatin1String(action)).toString();
        return text.isEmpty() ? english : text;
    }

    QStringList mountRoots()
    {
        m_actions.clear();
        m_services.clear();
        m_queued.clear();
        m_live = false;
        QFile f(QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation) + QStringLiteral("/rclonefox/overlay.json"));
        if (!f.open(QIODevice::ReadOnly)) {
            return {};
        }
        QStringList roots;
        const QJsonObject state = QJsonDocument::fromJson(f.readAll()).object();
        m_labels = state.value(QLatin1String("labels")).toObject();
        // the queue is only current while the rclonefox that wrote it runs
        m_live = sameProcess(state.value(QLatin1String("pid")).toInteger(), state.value(QLatin1String("start")).toInteger());
        const QJsonArray mounts = state.value(QLatin1String("mounts")).toArray();
        for (const QJsonValue &v : mounts) {
            const QString root = QDir::cleanPath(v.toObject().value(QLatin1String("root")).toString());
            if (!root.isEmpty() && root != QLatin1String("/")) {
                roots.append(root);
                const QJsonObject mount = v.toObject();
                QJsonArray actions = mount.value(QLatin1String("actions")).toArray();
                if (actions.isEmpty() && mount.value(QLatin1String("nextcloud")).toBool()) {
                    // state written by an older rclonefox: only the public link
                    actions.append(QJsonArray{QStringLiteral("share"), label("share", QStringLiteral("Create public link…"))});
                }
                m_actions.insert(root, actions);
                QStringList queued;
                for (const QJsonValue &q : mount.value(QLatin1String("queued")).toArray()) {
                    queued.append(q.toString());
                }
                m_queued.insert(root, queued);
                m_services.insert(root, mount.value(QLatin1String("service")).toString());
            }
        }
        return roots;
    }
};

K_PLUGIN_CLASS_WITH_JSON(RclonefoxMenu, "rclonefoxmenu.json")

#include "rclonefoxmenu.moc"
