/* One Google map component for the salesperson and administrator route views. */
(() => {
	"use strict";
	let loader;
	function loadMaps(key) {
		if (window.google?.maps?.Map) return Promise.resolve(window.google.maps);
		if (loader) return loader;
		loader = new Promise((resolve, reject) => {
			const script = document.createElement("script");
			const timeout = setTimeout(() => reject(Error("Google Maps loading timed out.")), 20000);
			window.smartDSRGoogleMapsReady = () => { clearTimeout(timeout); resolve(window.google.maps); };
			script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(key)}&callback=smartDSRGoogleMapsReady&loading=async&v=quarterly`;
			script.async = true;
			script.onerror = () => { clearTimeout(timeout); loader = null; reject(Error("Google Maps could not load.")); };
			document.head.append(script);
		});
		return loader;
	}
	const markup = () => `<section class="dsr-route-section"><div class="dsr-route-toolbar"><h3>Travelled Route</h3><button type="button" data-route-refresh>Calculate road KM</button></div><p data-route-status role="status">Loading journey…</p><div data-route-map class="dsr-route-map" hidden></div><p class="hint">Road totals update every 12 minutes while this view is open. Roads between GPS fixes, including missing tracking sections, are estimates. Actual detours during gaps cannot be confirmed.</p><p class="hint" data-route-evidence></p></section>`;
	function mount(container, fetchRoute, onUpdate) {
		const section = container.querySelector(".dsr-route-section");
		const status = section.querySelector("[data-route-status]");
		const button = section.querySelector("[data-route-refresh]");
		const canvas = section.querySelector("[data-route-map]");
		let disposed = false, busy = false, timer, map, objects = [];
		const cleanup = () => {
			disposed = true; clearTimeout(timer);
			objects.forEach((object) => object.setMap(null)); objects = [];
			container.removeEventListener("close", cleanup);
		};
		container.addEventListener("close", cleanup); container.routeCleanup = cleanup;
		async function refresh() {
			if (disposed || busy || !section.isConnected || container.open === false) return;
			busy = true; button.disabled = true; clearTimeout(timer);
			status.textContent = "Calculating Google road distance…";
			try {
				const data = await fetchRoute();
				if (disposed || !section.isConnected) return;
				const count = (data.points || []).length;
				section.querySelector("[data-route-evidence]").textContent = `${count} GPS readings · Verified GPS: ${Number(data.verified_km || 0).toFixed(2)} KM`;
				status.textContent = data.total_km == null ? (data.route_message || "Google route unavailable.") : `Total Journey: ${Number(data.total_km).toFixed(2)} KM · Google road estimate`;
				onUpdate?.(data);
				objects.forEach((object) => object.setMap(null)); objects = [];
				const points = (data.points || []).filter(p => Number.isFinite(p.latitude) && Number.isFinite(p.longitude) && Math.abs(p.latitude) <= 90 && Math.abs(p.longitude) <= 180 && !(p.latitude === 0 && p.longitude === 0));
				if (data.maps_browser_key && (points.length || data.segments?.length)) {
					const maps = await loadMaps(data.maps_browser_key);
					if (disposed) return;
					canvas.hidden = false;
					if (!map) map = new maps.Map(canvas, {center: {lat: 22.5, lng: 79}, zoom: 5, mapTypeControl: false, streetViewControl: false});
					const bounds = new maps.LatLngBounds();
					for (const segment of data.segments) {
						const path = segment.coordinates.map(([lat, lng]) => ({lat, lng}));
						path.forEach((point) => bounds.extend(point));
						objects.push(new maps.Polyline({map, path, strokeColor: "#0d9488", strokeWeight: 4}));
					}
					for (const point of points) bounds.extend({lat: point.latitude, lng: point.longitude});
					for (const visit of data.visits || []) {
						if (!Number.isFinite(visit.latitude) || !Number.isFinite(visit.longitude) || (visit.latitude === 0 && visit.longitude === 0)) continue;
						objects.push(new maps.Marker({map, position: {lat: visit.latitude, lng: visit.longitude}, title: `Dealer stop: ${visit.customer || "Visit"}`}));
					}
					for (const [point, title] of [[points[0], "Start"], [points[points.length - 1], data.status === "Active" ? "Latest GPS" : "End"]]) {
						if (point) objects.push(new maps.Marker({map, position: {lat: point.latitude, lng: point.longitude}, title}));
					}
					map.fitBounds(bounds);
					if (!data.segments?.length) {
						status.textContent += " · Recorded locations shown; no road route is available yet.";
					}
				} else canvas.hidden = true;
				if (data.status === "Active") timer = setTimeout(refresh, Math.max(720, data.update_interval_seconds || 720) * 1000);
			} catch (error) {
				if (!disposed) status.textContent = error.message || "Google route could not be calculated.";
			} finally { busy = false; if (!disposed) button.disabled = false; }
		}
		button.onclick = refresh; refresh(); return cleanup;
	}
	window.SmartDSRRoute = { markup, mount };
})();
