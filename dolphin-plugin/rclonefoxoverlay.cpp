// SPDX-License-Identifier: GPL-3.0-or-later
// Status emblems for files inside rclone mounts, shown by Dolphin and other KIO file views.
//
// rclonefox writes ~/.cache/rclonefox/overlay.json with each mount's root, its
// cache folder and the paths queued for upload. This plugin only ever looks at
// that file and at the local cache folder; it never touches the mount itself,
// so a slow or stalled remote cannot freeze the file manager.

#include <KOverlayIconPlugin>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QList>
#include <QPair>
#include <QSet>
#include <QStandardPaths>
#include <QTimer>
#include <QUrl>

class RclonefoxOverlay : public KOverlayIconPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.kde.overlayicon.rclonefox" FILE "rclonefoxoverlay.json")

public:
    explicit RclonefoxOverlay(QObject *parent = nullptr)
        : KOverlayIconPlugin(parent)
    {
        const QString dir = QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation) + QStringLiteral("/rclonefox");
        QDir().mkpath(dir);
        m_file = dir + QStringLiteral("/overlay.json");
        m_watcher.addPath(dir); // the file is replaced atomically, so watch its folder
        connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, &RclonefoxOverlay::reload);
        // Files become cached when opened without the state file changing: look again now and then.
        m_timer.setInterval(15000);
        connect(&m_timer, &QTimer::timeout, this, &RclonefoxOverlay::recheck);
        load();
    }

    QStringList getOverlays(const QUrl &item) override
    {
        if (!item.isLocalFile()) {
            return {};
        }
        const QString path = QDir::cleanPath(item.toLocalFile());
        const QStringList overlays = compute(path);
        if (m_seen.size() > 20000) {
            m_seen.clear();
        }
        if (inAnyMount(path)) {
            m_seen.insert(path, overlays);
            if (!m_timer.isActive()) {
                m_timer.start();
            }
        }
        return overlays;
    }

private:
    struct Mount {
        QString root;
        QString data;
        QString meta;
        bool live = false;        // rclonefox is running, so the queue below is current
        QSet<QString> queued;     // files waiting to upload, relative to the root
        QSet<QString> queuedDirs; // every folder above one of them ("" is the root)
    };

    bool inAnyMount(const QString &path) const
    {
        for (const Mount &m : m_mounts) {
            if (path == m.root || path.startsWith(m.root + QLatin1Char('/'))) {
                return true;
            }
        }
        return false;
    }

    bool kept(const QString &path) const
    {
        for (const QString &pin : m_pins) {
            if (path == pin || path.startsWith(pin + QLatin1Char('/'))) {
                return true;
            }
        }
        return false;
    }

    // Without rclonefox running there is no queue to consult, so read rclone's own record for the file.
    static bool notUploaded(const QString &metaPath)
    {
        QFile f(metaPath);
        if (!f.open(QIODevice::ReadOnly)) {
            return false;
        }
        return QJsonDocument::fromJson(f.read(1 << 20)).object().value(QLatin1String("Dirty")).toBool();
    }

    // Is the process that wrote the state file still the one running under that pid?
    // A pid alone can be reused by another program after rclonefox has gone.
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

    QStringList compute(const QString &path) const
    {
        for (const Mount &m : m_mounts) {
            if (path == m.root) {
                return m.queued.isEmpty() ? QStringList{} : QStringList{QStringLiteral("rclonefox-syncing")};
            }
            if (!path.startsWith(m.root + QLatin1Char('/'))) {
                continue;
            }
            const QString rel = path.mid(m.root.size() + 1);
            if (m.queued.contains(rel) || m.queuedDirs.contains(rel)) {
                return {QStringLiteral("rclonefox-syncing")};
            }
            if (m.data.isEmpty()) {
                return {};
            }
            const QFileInfo cached(m.data + QLatin1Char('/') + rel);
            if (!cached.exists()) {
                return {QStringLiteral("rclonefox-cloud")}; // nothing of it is on this device
            }
            if (!m.live && !cached.isDir() && notUploaded(m.meta + QLatin1Char('/') + rel)) {
                return {QStringLiteral("rclonefox-syncing")};
            }
            if (kept(path)) {
                return {QStringLiteral("rclonefox-kept")};
            }
            // A folder with something cached below it gets no emblem; a cached file is local.
            return cached.isDir() ? QStringList{} : QStringList{QStringLiteral("rclonefox-local")};
        }
        return {};
    }

    void load()
    {
        m_mounts.clear();
        m_pins.clear();
        QFile f(m_file);
        if (!f.open(QIODevice::ReadOnly)) {
            return;
        }
        const QJsonObject root = QJsonDocument::fromJson(f.readAll()).object();
        // Queue information is only trusted while rclonefox is running.
        const bool alive = sameProcess(root.value(QLatin1String("pid")).toInteger(), root.value(QLatin1String("start")).toInteger());
        const QJsonArray mounts = root.value(QLatin1String("mounts")).toArray();
        for (const QJsonValue &v : mounts) {
            const QJsonObject o = v.toObject();
            Mount m;
            m.root = QDir::cleanPath(o.value(QLatin1String("root")).toString());
            m.data = o.value(QLatin1String("data")).toString();
            m.meta = o.value(QLatin1String("meta")).toString();
            m.live = alive;
            if (m.root.isEmpty() || m.root == QLatin1String("/")) {
                continue;
            }
            if (alive) {
                const QJsonArray queued = o.value(QLatin1String("queued")).toArray();
                for (const QJsonValue &q : queued) {
                    const QString rel = q.toString();
                    m.queued.insert(rel);
                    int slash = rel.lastIndexOf(QLatin1Char('/'));
                    while (slash > 0) {
                        const QString dir = rel.left(slash);
                        if (m.queuedDirs.contains(dir)) {
                            break;
                        }
                        m.queuedDirs.insert(dir);
                        slash = dir.lastIndexOf(QLatin1Char('/'));
                    }
                }
            }
            m_mounts.append(m);
        }
        const QJsonArray pins = root.value(QLatin1String("pins")).toArray();
        for (const QJsonValue &p : pins) {
            m_pins.append(QDir::cleanPath(p.toString()));
        }
    }

    void reload()
    {
        load();
        recheck();
    }

    void recheck()
    {
        // Dolphin answers the signal by calling getOverlays() at once, which may clear m_seen:
        // so the signals go out only after the loop over it has ended.
        QList<QPair<QString, QStringList>> changed;
        for (auto it = m_seen.begin(); it != m_seen.end(); ++it) {
            const QStringList now = compute(it.key());
            if (now != it.value()) {
                it.value() = now;
                changed.append({it.key(), now});
            }
        }
        for (const auto &c : std::as_const(changed)) {
            Q_EMIT overlaysChanged(QUrl::fromLocalFile(c.first), c.second);
        }
    }

    QString m_file;
    QList<Mount> m_mounts;
    QStringList m_pins;
    QHash<QString, QStringList> m_seen; // what each asked-about path was last told
    QFileSystemWatcher m_watcher;
    QTimer m_timer;
};

#include "rclonefoxoverlay.moc"
