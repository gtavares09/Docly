import { ChangeDetectionStrategy, Component, computed, model, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiParam, ApiRequestBody, ApiResponse, JsonSchema, ParamIn } from '../../core/models';
import { Icon } from '../../shared/icon';
import { formatValue, prettyJson, sampleFromSchema, schemaType } from '../../shared/schema';

const TYPES = ['string', 'integer', 'number', 'boolean', 'array', 'object'];

function parseLoose(text: string): unknown {
  const t = text.trim();
  if (t === '') return undefined;
  try {
    return JSON.parse(t);
  } catch {
    return t;
  }
}

/* ======================================================================= parâmetros */
@Component({
  selector: 'app-params-editor',
  imports: [FormsModule, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (params().length) {
      <div class="edit-table">
        @for (p of params(); track $index; let i = $index) {
          <div class="edit-row">
            <div class="edit-grid params">
              <input class="input input-sm code" [ngModel]="p.name" (ngModelChange)="patch(i, { name: $event })" placeholder="nome" aria-label="Nome" spellcheck="false" />
              <select class="select input-sm" [ngModel]="p.in" (ngModelChange)="patch(i, { in: $event, required: $event === 'path' ? true : p.required })" aria-label="Local">
                <option value="path">path</option>
                <option value="query">query</option>
                <option value="header">header</option>
                <option value="cookie">cookie</option>
              </select>
              <select class="select input-sm" [ngModel]="type(p.schema)" (ngModelChange)="patchSchema(i, { type: $event })" aria-label="Tipo">
                @for (t of types; track t) {
                  <option [value]="t">{{ t }}</option>
                }
              </select>
              <label class="check"><input type="checkbox" [ngModel]="p.required" (ngModelChange)="patch(i, { required: $event })" /> Obrigatório</label>
              <button class="btn btn-ghost btn-icon btn-sm" (click)="remove(i)" aria-label="Remover parâmetro"><app-icon name="trash" [size]="14" /></button>
            </div>
            <input class="input input-sm" [ngModel]="p.description" (ngModelChange)="patch(i, { description: $event })" placeholder="Descrição (aceita markdown)" aria-label="Descrição" />
            <div class="edit-grid triple">
              <input class="input input-sm" [ngModel]="fmt(p.schema.default)" (ngModelChange)="patchSchema(i, { default: parse($event) })" placeholder="Padrão" aria-label="Valor padrão" />
              <input class="input input-sm" [ngModel]="fmt(p.schema.example)" (ngModelChange)="patchSchema(i, { example: parse($event) })" placeholder="Exemplo" aria-label="Exemplo" />
              <input class="input input-sm" [ngModel]="(p.schema.enum ?? []).join(', ')" (ngModelChange)="patchEnum(i, $event)" placeholder="Valores aceitos: a, b, c" aria-label="Valores aceitos" />
            </div>
          </div>
        }
      </div>
    } @else {
      <p class="faint edit-empty">Nenhum parâmetro. Parâmetros de path como <code>{{ '{id}' }}</code> no caminho podem ser adicionados automaticamente.</p>
    }
    <div class="row edit-actions">
      <button class="btn btn-sm" (click)="add('query')"><app-icon name="plus" [size]="14" /> Parâmetro</button>
      <button class="btn btn-sm btn-ghost" (click)="add('header')"><app-icon name="plus" [size]="14" /> Header</button>
    </div>
  `,
})
export class ParamsEditor {
  readonly params = model<ApiParam[]>([]);
  protected readonly types = TYPES;
  protected readonly fmt = formatValue;
  protected readonly parse = parseLoose;

  protected type(s: JsonSchema) {
    return schemaType(s);
  }

  protected patch(i: number, change: Partial<ApiParam>) {
    this.params.update((list) => list.map((p, idx) => (idx === i ? { ...p, ...change } : p)));
  }

  protected patchSchema(i: number, change: Partial<JsonSchema>) {
    this.params.update((list) =>
      list.map((p, idx) => {
        if (idx !== i) return p;
        const schema = { ...p.schema, ...change };
        for (const k of Object.keys(change)) if (schema[k] === undefined) delete schema[k];
        return { ...p, schema };
      }),
    );
  }

  protected patchEnum(i: number, text: string) {
    const values = text.split(',').map((x) => x.trim()).filter(Boolean);
    this.patchSchema(i, { enum: values.length ? values : undefined });
  }

  protected add(loc: ParamIn) {
    this.params.update((list) => [...list, { name: '', in: loc, required: false, description: '', schema: { type: 'string' } }]);
  }

  protected remove(i: number) {
    this.params.update((list) => list.filter((_, idx) => idx !== i));
  }
}

/* ======================================================================= corpo */
interface FieldRow {
  name: string;
  type: string;
  required: boolean;
  description: string;
  example: string;
  schema: JsonSchema;
}

@Component({
  selector: 'app-body-editor',
  imports: [FormsModule, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!body()) {
      <div class="empty compact">
        <p>Este endpoint não recebe corpo.</p>
        <button class="btn btn-sm" (click)="enable()"><app-icon name="plus" [size]="14" /> Adicionar corpo da requisição</button>
      </div>
    } @else {
      <div class="edit-grid body-meta">
        <div class="field">
          <label>Content-Type</label>
          <select class="select input-sm" [ngModel]="body()!.contentType" (ngModelChange)="patch({ contentType: $event })">
            <option value="application/json">application/json</option>
            <option value="application/x-www-form-urlencoded">application/x-www-form-urlencoded</option>
            <option value="multipart/form-data">multipart/form-data</option>
            <option value="text/plain">text/plain</option>
            <option value="application/xml">application/xml</option>
          </select>
        </div>
        <label class="check body-req"><input type="checkbox" [ngModel]="body()!.required" (ngModelChange)="patch({ required: $event })" /> Corpo obrigatório</label>
        <div class="segmented">
          <button [class.active]="mode() === 'visual'" (click)="setMode('visual')">Campos</button>
          <button [class.active]="mode() === 'schema'" (click)="setMode('schema')">JSON Schema</button>
        </div>
        <button class="btn btn-sm btn-ghost btn-danger" (click)="body.set(null)">Remover corpo</button>
      </div>

      @if (mode() === 'visual') {
        <div class="edit-table">
          @for (f of fields(); track $index; let i = $index) {
            <div class="edit-row">
              <div class="edit-grid fields">
                <input class="input input-sm code" [ngModel]="f.name" (ngModelChange)="patchField(i, { name: $event })" placeholder="campo" aria-label="Nome do campo" spellcheck="false" />
                <select class="select input-sm" [ngModel]="f.type" (ngModelChange)="patchField(i, { type: $event })" aria-label="Tipo">
                  @for (t of types; track t) {
                    <option [value]="t">{{ t }}</option>
                  }
                </select>
                <label class="check"><input type="checkbox" [ngModel]="f.required" (ngModelChange)="patchField(i, { required: $event })" /> Obrigatório</label>
                <button class="btn btn-ghost btn-icon btn-sm" (click)="removeField(i)" aria-label="Remover campo"><app-icon name="trash" [size]="14" /></button>
              </div>
              <div class="edit-grid double">
                <input class="input input-sm" [ngModel]="f.description" (ngModelChange)="patchField(i, { description: $event })" placeholder="Descrição" aria-label="Descrição" />
                <input class="input input-sm" [ngModel]="f.example" (ngModelChange)="patchField(i, { example: $event })" placeholder="Exemplo" aria-label="Exemplo" />
              </div>
              @if (f.type === 'object' && f.schema.properties) {
                <p class="faint nested-note">Objeto com {{ objectKeys(f.schema).length }} campos aninhados — edite-os na aba JSON Schema.</p>
              }
            </div>
          }
        </div>
        <div class="row edit-actions">
          <button class="btn btn-sm" (click)="addField()"><app-icon name="plus" [size]="14" /> Campo</button>
        </div>
      } @else {
        <textarea class="textarea code schema-text" rows="14" [ngModel]="schemaText()" (ngModelChange)="onSchemaText($event)" spellcheck="false" aria-label="JSON Schema"></textarea>
        @if (schemaError()) {
          <p class="field-error">{{ schemaError() }}</p>
        }
      }

      <div class="field example-field">
        <div class="row">
          <label class="field-label">Exemplo de corpo</label>
          <span class="spacer"></span>
          <button class="btn btn-sm btn-ghost" (click)="generateExample()">Gerar a partir dos campos</button>
        </div>
        <textarea class="textarea code" rows="8" [ngModel]="exampleText()" (ngModelChange)="onExample($event)" spellcheck="false" aria-label="Exemplo de corpo"></textarea>
      </div>
    }
  `,
})
export class BodyEditor {
  readonly body = model<ApiRequestBody | null>(null);
  protected readonly types = TYPES;
  protected readonly mode = signal<'visual' | 'schema'>('visual');
  protected readonly schemaText = signal('');
  protected readonly schemaError = signal('');

  protected readonly fields = computed<FieldRow[]>(() => {
    const s = this.body()?.schema;
    return Object.entries(s?.properties ?? {}).map(([name, prop]) => ({
      name,
      type: schemaType(prop),
      required: !!s?.required?.includes(name),
      description: prop.description ?? '',
      example: formatValue(prop.example),
      schema: prop,
    }));
  });

  protected readonly exampleText = computed(() => {
    const ex = this.body()?.example;
    if (ex === undefined || ex === null) return '';
    return typeof ex === 'string' ? ex : JSON.stringify(ex, null, 2);
  });

  protected objectKeys(s: JsonSchema) {
    return Object.keys(s.properties ?? {});
  }

  protected enable() {
    this.body.set({ contentType: 'application/json', required: true, description: '', schema: { type: 'object', properties: {} }, example: null });
  }

  protected patch(change: Partial<ApiRequestBody>) {
    const b = this.body();
    if (b) this.body.set({ ...b, ...change });
  }

  private writeFields(rows: FieldRow[]) {
    const properties: Record<string, JsonSchema> = {};
    const required: string[] = [];
    rows.forEach((r) => {
      const key = r.name;
      const prop: JsonSchema = { ...r.schema, type: r.type };
      if (r.type !== 'object') delete prop.properties;
      if (r.type !== 'array') delete prop.items;
      else if (!prop.items) prop.items = { type: 'string' };
      if (r.description) prop.description = r.description;
      else delete prop.description;
      const ex = parseLoose(r.example);
      if (ex !== undefined) prop.example = ex;
      else delete prop.example;
      properties[key] = prop;
      if (r.required) required.push(key);
    });
    const schema: JsonSchema = { ...(this.body()?.schema ?? {}), type: 'object', properties };
    if (required.length) schema.required = required;
    else delete schema.required;
    this.patch({ schema });
  }

  protected patchField(i: number, change: Partial<FieldRow>) {
    this.writeFields(this.fields().map((f, idx) => (idx === i ? { ...f, ...change } : f)));
  }

  protected addField() {
    this.writeFields([...this.fields(), { name: `campo_${this.fields().length + 1}`, type: 'string', required: false, description: '', example: '', schema: { type: 'string' } }]);
  }

  protected removeField(i: number) {
    this.writeFields(this.fields().filter((_, idx) => idx !== i));
  }

  protected setMode(mode: 'visual' | 'schema') {
    if (mode === 'schema') {
      this.schemaText.set(JSON.stringify(this.body()?.schema ?? {}, null, 2));
      this.schemaError.set('');
    }
    this.mode.set(mode);
  }

  protected onSchemaText(text: string) {
    this.schemaText.set(text);
    try {
      const schema = JSON.parse(text);
      if (typeof schema !== 'object' || schema === null || Array.isArray(schema)) throw new Error();
      this.schemaError.set('');
      this.patch({ schema });
    } catch {
      this.schemaError.set('JSON inválido — as alterações serão aplicadas quando o JSON for válido.');
    }
  }

  protected onExample(text: string) {
    this.patch({ example: text.trim() ? parseLoose(text) : null });
  }

  protected generateExample() {
    const b = this.body();
    if (b) this.patch({ example: sampleFromSchema(b.schema) });
  }
}

/* ======================================================================= respostas */
@Component({
  selector: 'app-responses-editor',
  imports: [FormsModule, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="edit-table">
      @for (r of responses(); track $index; let i = $index) {
        <div class="edit-row">
          <div class="edit-grid responses">
            <input class="input input-sm code status-input status-code s{{ r.status.charAt(0) }}" [ngModel]="r.status" (ngModelChange)="patch(i, { status: $event })" placeholder="200" aria-label="Status HTTP" />
            <input class="input input-sm" [ngModel]="r.description" (ngModelChange)="patch(i, { description: $event })" placeholder="Descrição (ex.: Pedido criado)" aria-label="Descrição" />
            <input class="input input-sm code" [ngModel]="r.contentType" (ngModelChange)="patch(i, { contentType: $event })" placeholder="application/json" aria-label="Content-Type" />
            <button class="btn btn-ghost btn-icon btn-sm" (click)="remove(i)" aria-label="Remover resposta"><app-icon name="trash" [size]="14" /></button>
          </div>
          <textarea class="textarea code" rows="7" [ngModel]="r.example" (ngModelChange)="patch(i, { example: $event })" placeholder='{ "success": true }' spellcheck="false" aria-label="Exemplo de resposta"></textarea>
          <div class="row">
            <button class="btn btn-sm btn-ghost" (click)="patch(i, { example: pretty(r.example) })">Formatar JSON</button>
            @if (r.schema) {
              <span class="faint schema-note">Schema importado preservado ({{ count(r.schema) }} campos).</span>
            }
          </div>
        </div>
      } @empty {
        <p class="faint edit-empty">Nenhuma resposta documentada.</p>
      }
    </div>
    <div class="row edit-actions">
      <button class="btn btn-sm" (click)="add()"><app-icon name="plus" [size]="14" /> Resposta</button>
    </div>
  `,
})
export class ResponsesEditor {
  readonly responses = model<ApiResponse[]>([]);
  protected readonly pretty = prettyJson;

  protected count(s: JsonSchema) {
    const target = schemaType(s) === 'array' ? s.items : s;
    return Object.keys(target?.properties ?? {}).length;
  }

  protected patch(i: number, change: Partial<ApiResponse>) {
    this.responses.update((list) => list.map((r, idx) => (idx === i ? { ...r, ...change } : r)));
  }

  protected add() {
    const used = new Set(this.responses().map((r) => r.status));
    const status = ['200', '201', '400', '401', '404', '422', '500'].find((s) => !used.has(s)) ?? '200';
    this.responses.update((list) => [...list, { status, description: '', contentType: 'application/json', example: '', schema: null }]);
  }

  protected remove(i: number) {
    this.responses.update((list) => list.filter((_, idx) => idx !== i));
  }
}
