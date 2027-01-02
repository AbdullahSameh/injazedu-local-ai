{{-- CM-M3 E: where somebody writes. The text is the browser's until Send (D-CM-94): the script fills this part, and drawing the conversation again leaves it alone. --}}
<form class="inbox-field" wire:ignore data-field data-replaces="{{ __('Replace the text you have typed?') }}"
    data-no-answer="{{ __('No answer came. Your text is still here. Press Send again: it will not be sent twice.') }}"
    data-files="{{ json_encode(\App\Support\ReplyFile::forBrowser()) }}" data-wrong-kind="{{ __(\App\Services\ReplyFiles::WRONG_KIND) }}"
    data-too-large="{{ __(\App\Services\ReplyFiles::TOO_LARGE) }}" data-uploading="{{ __('Uploading the file: :percent %') }}"
    data-not-arrived="{{ __('The file did not arrive. Choose it again.') }}">
    <p class="inbox-answering" data-answering hidden>
        <span class="inbox-answers" dir="auto" data-words="{{ __('Answering: :text') }}"></span>
        <button type="button" class="inbox-press" data-answers-nothing>{{ __('Close') }}</button>
    </p>
    <textarea rows="2" dir="auto" autocomplete="off" aria-label="{{ __('Reply') }}" aria-describedby="inbox-keys" placeholder="{{ __('Write a reply…') }}"
        data-most="{{ \App\Services\ReplyService::MOST_CHARACTERS }}" data-most-beside-a-file="{{ \App\Services\ReplyService::MOST_BESIDE_A_FILE }}" data-typed></textarea>
    @include('filament.inbox.attached')
    <p class="inbox-field-foot">
        <button type="button" class="inbox-press" data-attaches>{{ __('Attach a file') }}</button>
        <input type="file" hidden data-chosen>
        <span class="inbox-quiet" id="inbox-keys">{{ __('Ctrl or ⌘ with Enter sends.') }}</span>
        <span class="inbox-count" dir="ltr" data-count></span>
        <button type="button" class="inbox-press" data-copy="" data-copies-typed data-word="{{ __('Copy text') }}" data-copied="{{ __('Copied') }}" hidden>{{ __('Copy text') }}</button>
        <x-filament::button type="submit" size="sm" data-sends>{{ __('Send') }}</x-filament::button>
    </p>
</form>
{{-- E7: a template in place of the field. The script fills it with what the server offers. --}}
<form class="inbox-field inbox-template" wire:ignore data-template hidden>
    <fieldset>
        <x-filament::input.wrapper>
            <x-filament::input.select :aria-label="__('Template')" data-chooses-template>
                <option value="">{{ __('Choose a template') }}</option>
            </x-filament::input.select>
        </x-filament::input.wrapper>
        <p class="inbox-quiet" data-no-template hidden>{{ __('There is no approved template that fits here.') }}</p>
        <button type="button" class="inbox-press" data-attaches hidden>{{ __('Attach a file') }}</button>
        <input type="file" hidden data-chosen>
        @include('filament.inbox.attached')
        <div class="inbox-values" data-most="{{ \App\Support\TemplateValues::MOST_CHARS }}" data-values></div>
    </fieldset>
    <p class="inbox-text inbox-finished" dir="auto" tabindex="0" role="group" aria-label="{{ __('This is what the customer gets') }}" data-finished></p>
    <p class="inbox-field-foot">
        <button type="button" class="inbox-press" data-closes-template>{{ __('Close') }}</button>
        <x-filament::button type="submit" size="sm" data-sends-template>{{ __('Send') }}</x-filament::button>
    </p>
</form>
