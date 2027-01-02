{{-- CM-M3 Files V, M: a file of a message. The script opens it large, and takes away what the browser cannot show: the link under it stays (V3). --}}
@if ($file->mark !== null)
    <span class="inbox-marked">
        <strong data-marked>{{ __(\App\Support\InboxWords::MARKS[$file->mark]) }}</strong>
        <span class="inbox-quiet">{{ __('Only some may open this file. Each opening is recorded.') }}</span>
        @if ($file->address !== null && $file->form === \App\Support\ShownFile::PICTURE)
            <button type="button" class="inbox-press" data-enlarges="{{ $file->address }}">{{ __('Open the file') }}</button>
        @elseif ($file->address !== null)
            <a class="inbox-press" href="{{ $file->address }}" data-downloads>{{ __('Open the file') }}</a>
        @endif
    </span>
@elseif ($file->address !== null && $file->form !== null)
    <span class="inbox-shown inbox-shown-{{ $file->form }}" wire:ignore wire:key="shown-{{ $item->key }}" data-shown>
        @if ($file->form === \App\Support\ShownFile::PICTURE)
            <button type="button" aria-label="{{ __('Open the file') }}" data-enlarges="{{ $file->address }}"><img src="{{ $file->address }}" alt="" loading="lazy" decoding="async"></button>
        @elseif ($file->form === \App\Support\ShownFile::SOUND)
            <audio src="{{ $file->address }}" controls preload="none"></audio>
        @else
            <video src="{{ $file->address }}" controls playsinline preload="none"></video>
        @endif
    </span>
@endif
@if ($file->gone !== null)
    <span class="inbox-quiet" data-gone>{{ $file->gone }}</span>
@endif
@if ($file->mark === null && ($file->name !== null || $file->address !== null))
    <span class="inbox-file">
        @if ($file->name !== null)
            <bdi data-file>{{ $file->name }}</bdi>
        @endif
        @if ($file->size !== null && $file->form === null)
            <bdi class="inbox-quiet" data-size>{{ $file->size }}</bdi>
        @endif
        @if ($file->address !== null)
            <a class="inbox-press" href="{{ $file->address }}" data-downloads>{{ __('Download') }}</a>
        @endif
    </span>
@endif
