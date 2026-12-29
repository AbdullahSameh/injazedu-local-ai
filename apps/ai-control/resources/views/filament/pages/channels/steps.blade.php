{{-- R1: what a number still needs, in this order. The first that is missing says what to do next. --}}
@php($next = array_search(false, $steps, true))
<ol style="display: grid; gap: 0.75rem;">
    @foreach ($steps as $step => $done)
        <li style="display: flex; align-items: center; gap: 0.5rem; {{ $step === $next ? 'font-weight: 600;' : '' }}">
            <x-filament::icon :icon="$done ? 'heroicon-m-check-circle' : 'heroicon-o-minus-circle'" style="width: 1.25rem; height: 1.25rem; flex: none;" />
            <span>{{ __(\App\Support\ChannelStatus::STEPS[$step]) }}</span>
            <x-filament::badge :color="$done ? 'success' : 'gray'">
                {{ $done ? __('Done') : ($step === 'connect' ? __('Comes with the next release') : __('Missing')) }}
            </x-filament::badge>
        </li>
    @endforeach
</ol>
