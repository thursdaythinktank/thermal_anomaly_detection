<script lang="ts">
	import { onMount, onDestroy } from 'svelte';
	import type { SolarPotential } from '$api/client';
	import { mapCenter } from '$stores';

	export let map: google.maps.Map;
	export let solarPotential: SolarPotential;

	let panelPolygons: google.maps.Polygon[] = [];
	let infoWindow: google.maps.InfoWindow | null = null;

	// Panel dimensions (standard residential panel ~1.7m x 1.0m)
	const PANEL_WIDTH = 1.7;
	const PANEL_HEIGHT = 1.0;
	const PANEL_GAP = 0.1;

	onMount(() => {
		drawPanels();
	});

	onDestroy(() => {
		clearPanels();
	});

	function clearPanels() {
		panelPolygons.forEach(p => p.setMap(null));
		panelPolygons = [];
		if (infoWindow) {
			infoWindow.close();
			infoWindow = null;
		}
	}

	function drawPanels() {
		clearPanels();

		if (!solarPotential.panel_configs?.length) return;

		const center = $mapCenter;
		const optimalConfig = solarPotential.panel_configs[0];

		if (!optimalConfig) return;

		// Calculate grid layout
		const panelsCount = optimalConfig.panels_count;
		const cols = Math.ceil(Math.sqrt(panelsCount * (PANEL_WIDTH / PANEL_HEIGHT)));
		const rows = Math.ceil(panelsCount / cols);

		// Get azimuth for rotation
		const azimuth = optimalConfig.roof_segment_summary?.azimuth_degrees || 180;

		// Create info window
		infoWindow = new google.maps.InfoWindow();

		let panelIndex = 0;
		for (let row = 0; row < rows && panelIndex < panelsCount; row++) {
			for (let col = 0; col < cols && panelIndex < panelsCount; col++) {
				const offsetX = (col - cols / 2) * (PANEL_WIDTH + PANEL_GAP);
				const offsetY = (row - rows / 2) * (PANEL_HEIGHT + PANEL_GAP);

				const panelCenter = offsetLatLng(center, offsetY, offsetX);
				const corners = getPanelCorners(panelCenter, azimuth);

				const polygon = new google.maps.Polygon({
					paths: corners,
					strokeColor: '#FFA500',
					strokeOpacity: 0.9,
					strokeWeight: 1,
					fillColor: '#1E3A5F',
					fillOpacity: 0.75,
					map: map
				});

				const panelNum = panelIndex + 1;
				polygon.addListener('click', (event: google.maps.MapMouseEvent) => {
					const energyPerPanel = optimalConfig.yearly_energy_dc_kwh / panelsCount;
					infoWindow?.setContent(`
						<div style="padding: 8px;">
							<strong>Panel #${panelNum}</strong><br/>
							Est. Annual: ${energyPerPanel.toFixed(0)} kWh<br/>
							Azimuth: ${azimuth}°
						</div>
					`);
					infoWindow?.setPosition(event.latLng);
					infoWindow?.open(map);
				});

				polygon.addListener('mouseover', () => {
					polygon.setOptions({ fillOpacity: 0.9 });
				});

				polygon.addListener('mouseout', () => {
					polygon.setOptions({ fillOpacity: 0.75 });
				});

				panelPolygons.push(polygon);
				panelIndex++;
			}
		}
	}

	function offsetLatLng(
		center: { lat: number; lng: number },
		metersNorth: number,
		metersEast: number
	): { lat: number; lng: number } {
		// Earth's radius in meters
		const R = 6378137;

		// Offset in radians
		const dLat = metersNorth / R;
		const dLng = metersEast / (R * Math.cos((Math.PI * center.lat) / 180));

		return {
			lat: center.lat + (dLat * 180) / Math.PI,
			lng: center.lng + (dLng * 180) / Math.PI
		};
	}

	function getPanelCorners(
		center: { lat: number; lng: number },
		azimuthDeg: number
	): google.maps.LatLngLiteral[] {
		const halfWidth = PANEL_WIDTH / 2;
		const halfHeight = PANEL_HEIGHT / 2;

		// Convert azimuth to radians (azimuth is clockwise from north)
		const azimuthRad = ((azimuthDeg - 90) * Math.PI) / 180;

		// Corner offsets before rotation
		const corners = [
			{ x: -halfWidth, y: -halfHeight },
			{ x: halfWidth, y: -halfHeight },
			{ x: halfWidth, y: halfHeight },
			{ x: -halfWidth, y: halfHeight }
		];

		// Rotate and convert to lat/lng
		return corners.map(corner => {
			const rotatedX = corner.x * Math.cos(azimuthRad) - corner.y * Math.sin(azimuthRad);
			const rotatedY = corner.x * Math.sin(azimuthRad) + corner.y * Math.cos(azimuthRad);
			return offsetLatLng(center, rotatedY, rotatedX);
		});
	}

	// Redraw when solar potential changes
	$: if (map && solarPotential) {
		drawPanels();
	}
</script>

<!-- Component is purely script-based, renders polygons on map -->
