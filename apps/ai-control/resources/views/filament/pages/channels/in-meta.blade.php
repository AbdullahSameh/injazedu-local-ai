{{-- 023 R2: a number as Meta lists it. The state is Meta's own word, as its pages show it too. --}}
<span>{{ __('Phone number ID') }} <bdi dir="ltr">{{ $meta->external_id }}</bdi></span>
@if (filled($meta->status))
    <span><bdi dir="ltr">{{ $meta->status }}</bdi></span>
@endif
@if ($quality = \App\Support\ChannelStatus::QUALITY[$meta->quality] ?? null)
    <x-filament::badge :color="\App\Support\ChannelStatus::QUALITY_COLORS[$meta->quality]">{{ __($quality) }}</x-filament::badge>
@endif
@if ($limit = $overview->limitOf($meta))
    <span>{{ $limit }}</span>
@endif
