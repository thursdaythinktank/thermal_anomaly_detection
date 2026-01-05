<script lang="ts">
	import { sites, sitesLoading, sitesError } from '$stores';
	import type { Site } from '$api/client';

	const BASE_URL = import.meta.env.VITE_BASE_URL || '';

	function formatDate(dateStr: string): string {
		return new Date(dateStr).toLocaleDateString('en-US', {
			year: 'numeric',
			month: 'short',
			day: 'numeric'
		});
	}

	function getSiteStatus(site: Site): { label: string; class: string } {
		// Mock status based on installation age
		if (!site.installation_date) {
			return { label: 'Unknown', class: 'badge-neutral' };
		}
		const installDate = new Date(site.installation_date);
		const ageYears = (Date.now() - installDate.getTime()) / (1000 * 60 * 60 * 24 * 365);

		if (ageYears < 2) return { label: 'Excellent', class: 'badge-success' };
		if (ageYears < 5) return { label: 'Good', class: 'badge-success' };
		if (ageYears < 10) return { label: 'Fair', class: 'badge-warning' };
		return { label: 'Aging', class: 'badge-danger' };
	}
</script>

<svelte:head>
	<title>Sites | Solar Analysis</title>
</svelte:head>

<div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
	<!-- Page header -->
	<div class="mb-8">
		<h1 class="text-2xl font-bold text-gray-900">Solar Installation Sites</h1>
		<p class="mt-1 text-sm text-gray-600">
			Manage and analyze solar installations with Google Solar API integration
		</p>
	</div>

	<!-- Stats overview -->
	{#if $sites.length > 0}
		<div class="grid grid-cols-1 md:grid-cols-4 gap-4 mb-8">
			<div class="card">
				<div class="text-sm text-gray-500">Total Sites</div>
				<div class="text-2xl font-bold text-gray-900">{$sites.length}</div>
			</div>
			<div class="card">
				<div class="text-sm text-gray-500">Total Capacity</div>
				<div class="text-2xl font-bold text-gray-900">
					{$sites.reduce((sum, s) => sum + (s.capacity_kw || 0), 0).toFixed(1)} kW
				</div>
			</div>
			<div class="card">
				<div class="text-sm text-gray-500">Locations</div>
				<div class="text-2xl font-bold text-gray-900">Tamil Nadu</div>
			</div>
			<div class="card">
				<div class="text-sm text-gray-500">API Status</div>
				<div class="flex items-center gap-2 mt-1">
					<span class="w-2 h-2 bg-green-500 rounded-full"></span>
					<span class="text-sm text-green-600">Connected</span>
				</div>
			</div>
		</div>
	{/if}

	<!-- Sites list -->
	{#if $sitesLoading}
		<div class="flex justify-center items-center h-64" role="status" aria-live="polite">
			<div class="animate-spin rounded-full h-12 w-12 border-b-2 border-solar-500" aria-hidden="true"></div>
			<span class="sr-only">Loading sites...</span>
		</div>
	{:else if $sitesError}
		<div class="card border-red-200 bg-red-50">
			<div class="flex items-center gap-3">
				<svg class="w-6 h-6 text-red-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
					<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>
				</svg>
				<div>
					<div class="font-medium text-red-800">Error loading sites</div>
					<div class="text-sm text-red-600">{$sitesError}</div>
				</div>
			</div>
		</div>
	{:else if $sites.length === 0}
		<div class="card text-center py-12">
			<svg class="mx-auto h-12 w-12 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
				<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10"/>
			</svg>
			<h3 class="mt-4 text-lg font-medium text-gray-900">No sites found</h3>
			<p class="mt-2 text-sm text-gray-500">Add your first solar installation site to get started.</p>
		</div>
	{:else}
		<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
			{#each $sites as site (site.id)}
				{@const status = getSiteStatus(site)}
				<a
					href="{BASE_URL}/sites/{site.id}"
					class="card hover:shadow-lg transition-shadow duration-200 cursor-pointer group"
				>
					<div class="flex justify-between items-start mb-4">
						<h3 class="text-lg font-semibold text-gray-900 group-hover:text-solar-600 transition-colors">
							{site.name}
						</h3>
						<span class="badge {status.class}">{status.label}</span>
					</div>

					<div class="space-y-3 text-sm">
						<div class="flex justify-between">
							<span class="text-gray-500">Capacity</span>
							<span class="font-medium text-gray-900">{site.capacity_kw || 'N/A'} kW</span>
						</div>
						<div class="flex justify-between">
							<span class="text-gray-500">Location</span>
							<span class="font-medium text-gray-900">
								{#if site.latitude && site.longitude}
									{site.latitude.toFixed(4)}°N, {site.longitude.toFixed(4)}°E
								{:else}
									N/A
								{/if}
							</span>
						</div>
						<div class="flex justify-between">
							<span class="text-gray-500">Installed</span>
							<span class="font-medium text-gray-900">
								{site.installation_date ? formatDate(site.installation_date) : 'N/A'}
							</span>
						</div>
					</div>

					<div class="mt-4 pt-4 border-t border-gray-100 flex items-center justify-between">
						<span class="text-xs text-gray-400">Click to view details</span>
						<svg class="w-5 h-5 text-gray-400 group-hover:text-solar-500 transition-colors" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"/>
						</svg>
					</div>
				</a>
			{/each}
		</div>
	{/if}
</div>
