import { TreeModel, IBasicFileSystemHost, Root, Directory } from 'react-aspen';
import { DecorationsManager } from 'aspen-decorations';

type ExpandableDirectory = Directory & {
  isExpanded: boolean;
  hardReloadPromise?: Promise<void> | null;
};

export class TreeModelX extends TreeModel {
  public readonly decorations: DecorationsManager;
  constructor(host: IBasicFileSystemHost, mountPath: string) {
    super(host, mountPath);
    this.decorations = new DecorationsManager(this.root as Root);

    const root = this.root as Root;
    const expandDirectory = root.expandDirectory.bind(root);
    const pendingExpands = new WeakMap<Directory, Promise<void>>();

    root.expandDirectory = (directory: Directory, ensureVisible = true) => {
      const dir = directory as ExpandableDirectory;
      const pending = pendingExpands.get(directory);
      if (pending && dir.hardReloadPromise) {
        // An expand is already awaiting this directory's load. Marking it
        // expanded lets that in-flight setExpanded() expand it once when the
        // load finishes, while keeping dir.expanded accurate for a subsequent
        // close or toggle before loading completes.
        dir.isExpanded = true;
        return pending;
      }

      const expandPromise = expandDirectory(directory, ensureVisible);
      if (dir.hardReloadPromise) {
        pendingExpands.set(directory, expandPromise);
        expandPromise.finally(() => {
          if (pendingExpands.get(directory) === expandPromise) {
            pendingExpands.delete(directory);
          }
        });
      }
      return expandPromise;
    };
  }
}
