/* Standing calendar view from the same local replica used by voice queries. */
Module.register("MMM-DashboardCalendar", {
    defaults: { maximumEntries: 8, replaceLegacyCalendar: true },
    start: function () { this.calendar = null; },
    getStyles: function () { return ["MMM-DashboardCalendar.css"]; },
    notificationReceived: function (notification, payload) {
        if (notification !== "MIRROR_CALENDAR_SYNC" || !payload || !Array.isArray(payload.events)) return;
        this.calendar = payload;
        if (this.config.replaceLegacyCalendar) {
            MM.getModules().withClass("calendar").enumerate((module) => {
                module.hide(0, () => {}, { lockString: "DASHBOARD_CALENDAR_LOCK" });
            });
        }
        this.updateDom(0);
    },
    getDom: function () {
        const root = document.createElement("div");
        root.className = "dashboard-calendar";
        if (!this.calendar) return root; // Keep the existing holidays until first sync.
        const heading = document.createElement("div");
        heading.className = "small bright";
        heading.textContent = "Lịch trình · 7 ngày";
        root.appendChild(heading);
        if (this.calendar.status !== "available") {
            const warning = document.createElement("div");
            warning.className = "xsmall dimmed";
            warning.textContent = this.calendar.status === "unavailable" ? "Chưa lấy được dữ liệu lịch" : "Dữ liệu đã lưu · chưa cập nhật";
            root.appendChild(warning);
        }
        const events = this.calendar.events.slice(0, Math.max(1, Math.min(12, this.config.maximumEntries)));
        if (!events.length && this.calendar.status !== "unavailable") {
            const empty = document.createElement("div");
            empty.className = "xsmall dimmed";
            empty.textContent = "Không có sự kiện trong dữ liệu lịch";
            root.appendChild(empty);
        }
        for (const event of events) {
            const row = document.createElement("div");
            row.className = "dashboard-calendar-event";
            if (/^#[0-9a-f]{6}$/i.test(event.color || "")) row.style.borderLeftColor = event.color;
            const title = document.createElement("div");
            title.className = "small";
            title.textContent = event.title || "Lịch trình";
            const detail = document.createElement("div");
            detail.className = "xsmall dimmed";
            const date = new Date(event.start);
            const formatted = Number.isNaN(date.getTime()) ? event.date : date.toLocaleDateString("vi-VN", {
                timeZone: this.calendar.timezone || "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit"
            });
            detail.textContent = `${formatted} · ${event.time || ""} · ${event.calendar_name || ""}`;
            row.appendChild(title);
            row.appendChild(detail);
            root.appendChild(row);
        }
        return root;
    }
});
