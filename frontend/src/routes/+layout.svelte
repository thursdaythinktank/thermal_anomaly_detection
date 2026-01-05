<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { sites, sitesLoading, sitesError, googleMapsApiKey } from '$stores';
	import { api } from '$api/client';

	// Base URLs from environment
	const BASE_URL = import.meta.env.VITE_BASE_URL || '';
	const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';
	const STREAMLIT_URL = import.meta.env.VITE_STREAMLIT_URL || '';

	onMount(async () => {
		// Load config and sites in parallel
		sitesLoading.set(true);
		try {
			const [config, siteList] = await Promise.all([
				api.getConfig(),
				api.getSites()
			]);
			sites.set(siteList);
			googleMapsApiKey.set(config.google_maps_api_key || '');
		} catch (e) {
			sitesError.set(e instanceof Error ? e.message : 'Failed to load sites');
			// Fallback to env var if API fails (for development)
			googleMapsApiKey.set(import.meta.env.VITE_GOOGLE_MAPS_API_KEY || '');
		} finally {
			sitesLoading.set(false);
		}
	});
</script>

<div class="min-h-screen bg-gray-50">
	<!-- Header -->
	<header class="bg-white shadow-sm border-b border-gray-200">
		<div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
			<div class="flex justify-between items-center h-16">
				<div class="flex items-center gap-3">
					<svg class="w-8 h-8 text-solar-500" fill="currentColor" viewBox="0 0 24 24">
						<path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"/>
					</svg>
					<a href="{BASE_URL}/" class="text-xl font-bold text-gray-900">Solar Analysis</a>
				</div>
				<nav class="flex items-center gap-6">
					<a href="{BASE_URL}/" class="text-gray-600 hover:text-gray-900 text-sm font-medium">Sites</a>
					<a href="{STREAMLIT_URL}" target="_blank" class="text-gray-600 hover:text-gray-900 text-sm font-medium">
						Streamlit Dashboard
					</a>
					<a href="{API_BASE_URL}/docs" target="_blank" class="text-gray-600 hover:text-gray-900 text-sm font-medium">
						API Docs
					</a>
				</nav>
			</div>
		</div>
	</header>

	<!-- Main content -->
	<main>
		<slot />
	</main>
</div>
