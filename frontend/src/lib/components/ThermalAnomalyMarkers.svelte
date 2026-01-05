<script lang="ts">
	import { onMount, onDestroy } from 'svelte';
	import type { ThermalAnomaly } from '$api/client';
	import { mapCenter } from '$stores';

	export let map: google.maps.Map;
	export let anomalies: ThermalAnomaly[];

	let markers: google.maps.Marker[] = [];
	let infoWindow: google.maps.InfoWindow | null = null;

	const SEVERITY_COLORS = {
		critical: '#EF4444',
		high: '#F97316',
		medium: '#EAB308',
		low: '#3B82F6'
	};

	const SEVERITY_ICONS = {
		critical: '🔴',
		high: '🟠',
		medium: '🟡',
		low: '🔵'
	};

	onMount(() => {
		createMarkers();
	});

	onDestroy(() => {
		clearMarkers();
	});

	function clearMarkers() {
		markers.forEach(m => m.setMap(null));
		markers = [];
		if (infoWindow) {
			infoWindow.close();
			infoWindow = null;
		}
	}

	function createMarkers() {
		clearMarkers();

		if (!anomalies.length) return;

		infoWindow = new google.maps.InfoWindow();
		const center = $mapCenter;

		// Distribute anomalies around the center
		// In a real implementation, these would have actual coordinates
		anomalies.forEach((anomaly, index) => {
			const angle = (index / anomalies.length) * 2 * Math.PI;
			const radius = 5 + (index % 3) * 3; // meters from center

			const position = offsetLatLng(
				center,
				radius * Math.cos(angle),
				radius * Math.sin(angle)
			);

			const color = SEVERITY_COLORS[anomaly.severity] || SEVERITY_COLORS.low;

			const marker = new google.maps.Marker({
				position,
				map,
				title: `${anomaly.anomaly_type} - ${anomaly.severity}`,
				icon: {
					path: google.maps.SymbolPath.CIRCLE,
					scale: anomaly.severity === 'critical' ? 12 : anomaly.severity === 'high' ? 10 : 8,
					fillColor: color,
					fillOpacity: 0.8,
					strokeColor: '#FFFFFF',
					strokeWeight: 2
				},
				animation: anomaly.severity === 'critical' ? google.maps.Animation.BOUNCE : undefined
			});

			marker.addListener('click', () => {
				infoWindow?.setContent(`
					<div style="padding: 12px; max-width: 250px;">
						<div style="display: flex; align-items: center; gap: 8px; margin-bottom: 8px;">
							<span style="font-size: 20px;">${SEVERITY_ICONS[anomaly.severity]}</span>
							<strong style="font-size: 14px;">${anomaly.anomaly_type}</strong>
						</div>
						<div style="font-size: 12px; color: #666; margin-bottom: 8px;">
							Panel: ${anomaly.panel_id}
						</div>
						<table style="font-size: 12px; width: 100%;">
							<tr>
								<td style="color: #888;">Severity</td>
								<td style="text-align: right; font-weight: 500; color: ${color};">
									${anomaly.severity.toUpperCase()}
								</td>
							</tr>
							<tr>
								<td style="color: #888;">Temp Delta</td>
								<td style="text-align: right; font-weight: 500;">
									+${anomaly.temperature_delta.toFixed(1)}°C
								</td>
							</tr>
							<tr>
								<td style="color: #888;">Confidence</td>
								<td style="text-align: right; font-weight: 500;">
									${(anomaly.confidence_score * 100).toFixed(0)}%
								</td>
							</tr>
							<tr>
								<td style="color: #888;">Detected</td>
								<td style="text-align: right;">
									${new Date(anomaly.detected_at).toLocaleDateString()}
								</td>
							</tr>
						</table>
					</div>
				`);
				infoWindow?.open(map, marker);
			});

			// Stop bouncing after 3 seconds for critical anomalies
			if (anomaly.severity === 'critical') {
				setTimeout(() => {
					marker.setAnimation(null);
				}, 3000);
			}

			markers.push(marker);
		});
	}

	function offsetLatLng(
		center: { lat: number; lng: number },
		metersNorth: number,
		metersEast: number
	): google.maps.LatLngLiteral {
		const R = 6378137;
		const dLat = metersNorth / R;
		const dLng = metersEast / (R * Math.cos((Math.PI * center.lat) / 180));

		return {
			lat: center.lat + (dLat * 180) / Math.PI,
			lng: center.lng + (dLng * 180) / Math.PI
		};
	}

	// Recreate markers when anomalies change
	$: if (map && anomalies) {
		createMarkers();
	}
</script>

<!-- Component is purely script-based, renders markers on map -->
