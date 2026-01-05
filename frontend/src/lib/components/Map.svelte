<script lang="ts">
	import { onMount, onDestroy, createEventDispatcher } from 'svelte';

	export let apiKey: string;
	export let center: { lat: number; lng: number };
	export let zoom = 19;
	export let mapType: 'satellite' | 'roadmap' | 'hybrid' | 'terrain' = 'satellite';

	const dispatch = createEventDispatcher<{ ready: google.maps.Map; error: Error }>();

	let mapContainer: HTMLDivElement;
	let map: google.maps.Map | null = null;
	let error: string | null = null;
	let loading = true;

	onMount(async () => {
		if (!apiKey) {
			error = 'Google Maps API key is required';
			loading = false;
			return;
		}

		try {
			// Dynamic import to avoid SSR issues
			const { Loader } = await import('@googlemaps/js-api-loader');
			const loader = new Loader({
				apiKey,
				version: 'weekly',
				libraries: ['geometry', 'places']
			});

			await loader.load();

			map = new google.maps.Map(mapContainer, {
				center,
				zoom,
				mapTypeId: mapType,
				tilt: 0,
				mapTypeControl: true,
				mapTypeControlOptions: {
					position: google.maps.ControlPosition.TOP_RIGHT
				},
				streetViewControl: false,
				fullscreenControl: true,
				zoomControl: true,
				styles: [
					{
						featureType: 'poi',
						elementType: 'labels',
						stylers: [{ visibility: 'off' }]
					}
				]
			});

			dispatch('ready', map);
		} catch (e) {
			const errorMessage = e instanceof Error ? e.message : 'Failed to load Google Maps';
			error = errorMessage;
			console.error('Error loading Google Maps:', e);
			dispatch('error', e instanceof Error ? e : new Error(errorMessage));
		} finally {
			loading = false;
		}
	});

	onDestroy(() => {
		map = null;
	});

	// Update center when prop changes
	$: if (map && center) {
		map.setCenter(center);
	}

	// Update zoom when prop changes
	$: if (map && zoom) {
		map.setZoom(zoom);
	}
</script>

<div class="map-container" bind:this={mapContainer}>
	{#if loading}
		<div class="loading-overlay" role="status" aria-live="polite">
			<div class="loading-spinner"></div>
			<span>Loading map...</span>
		</div>
	{:else if error}
		<div class="error-overlay" role="alert">
			<svg class="error-icon" fill="none" stroke="currentColor" viewBox="0 0 24 24">
				<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"/>
			</svg>
			<span class="error-message">{error}</span>
		</div>
	{:else if map}
		<slot />
	{/if}
</div>

<style>
	.map-container {
		width: 100%;
		height: 100%;
		position: relative;
	}

	.loading-overlay,
	.error-overlay {
		position: absolute;
		inset: 0;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 1rem;
		background: #f3f4f6;
		color: #6b7280;
	}

	.error-overlay {
		background: #fef2f2;
		color: #dc2626;
	}

	.loading-spinner {
		width: 2rem;
		height: 2rem;
		border: 3px solid #e5e7eb;
		border-top-color: #3b82f6;
		border-radius: 50%;
		animation: spin 1s linear infinite;
	}

	.error-icon {
		width: 3rem;
		height: 3rem;
	}

	.error-message {
		font-weight: 500;
	}

	@keyframes spin {
		to { transform: rotate(360deg); }
	}
</style>
