{{--
    One line of the channel pages (PF-M4b): a name with badges, facts, buttons, and what belongs under it. Without a table,
    because a page has one Filament table and Channels has four lists. It wraps on a phone.
--}}
@props(['name', 'url' => null, 'nested' => false, 'badges' => null, 'actions' => null, 'below' => null, 'key' => null])
<div wire:key="{{ $key }}" style="padding-block: 0.75rem; {{ $nested ? 'margin-inline-start: 1rem; padding-inline-start: 1rem; border-inline-start: 2px solid var(--gray-300);' : 'border-bottom: 1px solid var(--gray-200);' }}">
    <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem 1rem;">
        <strong dir="auto">
            @if ($url)
                <x-filament::link :href="$url" size="md">{{ $name }}</x-filament::link>
            @else
                {{ $name }}
            @endif
        </strong>
        {{ $badges }}
        <div style="display: flex; flex-wrap: wrap; gap: 0.25rem 1rem; font-size: 0.875rem;">{{ $slot }}</div>
        @if ($actions)
            <div style="display: flex; flex-wrap: wrap; gap: 0.5rem 1rem; margin-inline-start: auto;">{{ $actions }}</div>
        @endif
    </div>
    {{ $below }}
</div>
