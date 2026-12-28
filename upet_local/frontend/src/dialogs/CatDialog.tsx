import { api } from '../api/client';
import { queryClient } from '../api/hooks';
import type { Cat } from '../api/types';
import { FormDialog } from '../ui/dialog';
import { Check, Field } from '../ui/fields';
import { toast } from '../ui/toast';

export function CatDialog({ cat, onClose }: { cat?: Cat; onClose: () => void }) {
  const save = async (f: FormData) => {
    await api.saveCat(cat?.id ?? null, { name: f.get('name'), weight: Number(f.get('weight')), follow: f.has('follow'), birthday: f.get('birthday'), notes: f.get('notes') });
    await queryClient.invalidateQueries();
    onClose();
    toast(cat ? 'Saved.' : 'Cat added.');
  };
  return (
    <FormDialog title={cat ? `Edit ${cat.name}` : 'Add a cat'} submit={cat ? 'Save' : 'Add cat'} onSubmit={save} onClose={onClose}>
      <Field label="Name" name="name" required maxLength={24} defaultValue={cat?.name} autoComplete="off" />
      <Field label="Weight in kg" name="weight" type="number" required min={0.5} max={20} step={0.01} inputMode="decimal" defaultValue={cat?.weight} note="The box uses the weight to recognize the cat." />
      <Check name="follow" defaultChecked={cat?.follow ?? true} label="Keep the weight up to date from visits" note="Helps with growing cats. Turn it off if your cats weigh nearly the same." />
      <Field label="Birthday (optional)" name="birthday" type="date" defaultValue={cat?.birthday} />
      <label className="grid gap-1 font-medium">Notes (optional)<textarea name="notes" maxLength={500} defaultValue={cat?.notes} className="input min-h-21 resize-y" /></label>
    </FormDialog>
  );
}
