/* Paste into the renderer DevTools on the target Pi. No network or configuration writes.
 * await measureMirror(60); capture idle/listening/speaking/photo/music separately.
 */
async function measureMirror(seconds = 60) {
    const intervals = [];
    const longTasks = [];
    const started = performance.now();
    let last = started;
    let observer;
    if (typeof PerformanceObserver !== 'undefined' && PerformanceObserver.supportedEntryTypes.includes('longtask')) {
        observer = new PerformanceObserver((list) => list.getEntries().forEach((entry) => longTasks.push(entry.duration)));
        observer.observe({ entryTypes: ['longtask'] });
    }
    await new Promise((resolve) => {
        const frame = (now) => {
            intervals.push(now - last);
            last = now;
            if (now - started >= seconds * 1000) resolve();
            else requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
    });
    if (observer) observer.disconnect();
    intervals.sort((a, b) => a - b);
    const result = {
        duration_ms: last - started, frames: intervals.length,
        frame_p50_ms: intervals[Math.floor(intervals.length * .5)],
        frame_p95_ms: intervals[Math.min(intervals.length - 1, Math.floor(intervals.length * .95))],
        long_tasks: longTasks.length, long_task_total_ms: longTasks.reduce((a, b) => a + b, 0),
        heap_bytes: performance.memory ? performance.memory.usedJSHeapSize : null,
        user_agent: navigator.userAgent, pixel_ratio: devicePixelRatio
    };
    console.table(result);
    return result;
}
