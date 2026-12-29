{{-- Vault C3: can its service open it? --}}
@php($state = \App\Support\ChannelStatus::ofSecret($secret, $lookedAt))
<x-filament::badge :color="\App\Support\ChannelStatus::SECRET_COLORS[$state]">{{ __(\App\Support\ChannelStatus::SECRET_STATES[$state]) }}</x-filament::badge>
